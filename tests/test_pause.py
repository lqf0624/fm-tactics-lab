"""Pause: the cancel path under another name. Finished matches are kept, the rest are played on resuming."""
import json
import threading
import unittest
from unittest.mock import patch

from server_inputs import app, scenario
import desktop_resume
from test_history import HistoryCase, match, without_private


class PauseCase(HistoryCase):
    def setUp(self):
        super().setUp()
        app.WORKER['job'] = None
        self.stops, self.played = {}, []
        test = self

        class Runner:
            counted_sessions = True

            def __init__(self, *args, **kwargs):
                self.stop = threading.Event()

            def cancel(self):
                self.stop.set()

            def run(self, tasks, result, progress):
                for task in tasks:
                    if self.stop.is_set():
                        return
                    test.played.append(task['seed'])
                    task['path'].write_text(f"log {task['seed']}", encoding='utf8')
                    teams = [{'xg': 1, 'possession': .5, 'shots': 9, 'completed_passes': 5, 'passes': 10}] * 2
                    result({**match(task['seed'], 0), 'log': task['path'].name, 'statistics': {'teams': teams}})
                    progress([])
                    for path in test.stops.pop(len(test.played), ()):
                        test.post(path, {'id': test.id})

        for patcher in (patch.object(app, 'DesktopWarmRunner', Runner), patch.object(desktop_resume, 'validate_saved_run')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def begin(self, count=4):
        self.id = self.post('/api/run', {'scenario': scenario(), 'workers': 1, 'seed_mode': 'fixed', 'first_seed': 1, 'count': count}, 202)['id']
        return app.JOBS[self.id]

    def work(self):
        """Run what waits for the worker thread."""
        function, *args = self.submitted.pop(0)
        function(*args)

    def resume(self, status=202):
        return self.post('/api/resume', {'id': self.id, 'workers': 1}, status)


class PauseTests(PauseCase):
    def test_a_paused_experiment_survives_a_restart_and_plays_every_match_once(self):
        job = self.begin()
        self.assertFalse(self.post('/api/pause', {'id': self.id})['accepted'])  # still queued
        self.assertFalse(job.get('pausable'))
        self.stops[2] = ['/api/pause']
        self.work()
        self.assertEqual((job['status'], job['completed'], job['pausable']), ('paused', 2, True))
        self.start()
        job = app.JOBS[self.id]
        self.assertEqual((job['status'], job['completed'], job.get('error')), ('paused', 2, None))
        self.assertEqual(self.get('/api/jobs?brief=1')[0]['status'], 'paused')
        job['elapsed_seconds'] = 100
        self.resume()
        self.assertEqual((job['status'], job['pausable'], job['eta_seconds']), ('queued', False, None))
        self.work()
        self.assertEqual((job['status'], self.played), ('complete', [1, 2, 3, 4]))
        self.assertTrue(100 <= job['elapsed_seconds'] < 110)

    def test_cancel_wins_over_pause(self):
        for order in (['/api/pause', '/api/cancel'], ['/api/cancel', '/api/pause']):
            job = self.begin()
            self.stops[len(self.played) + 1] = order
            self.work()
            self.assertEqual((job['status'], job['completed']), ('cancelled', 1))

    def test_a_paused_experiment_can_be_cancelled(self):
        self.begin()
        self.stops[1] = ['/api/pause']
        self.work()
        self.assertTrue(self.post('/api/cancel', {'id': self.id})['accepted'])
        self.start()
        self.assertEqual(app.JOBS[self.id]['status'], 'cancelled')

    def test_a_stop_at_the_last_match_leaves_it_complete(self):
        for path in ('/api/pause', '/api/cancel'):
            job = self.begin(2)
            self.stops[len(self.played) + 2] = [path]
            self.work()
            self.assertEqual((job['status'], job['completed']), ('complete', 2))
            self.assertFalse(self.post('/api/pause', {'id': self.id})['accepted'])
            self.post('/api/cancel', {'id': self.id})
            self.assertEqual(job['status'], 'complete')

    def test_the_check_is_not_named_once_matches_play_again(self):
        job = self.begin()
        self.stops[2] = ['/api/pause']
        self.work()
        self.resume()
        real, seen = app.check_finished_runs, []

        def checking(job, known, planned, progress):
            progress(1, 2)
            seen.append(job['stage'])
            return real(job, known, planned, progress)

        def executing(job, scenarios, seeds):
            seen.append(job['stage'])
        with patch.object(app, 'check_finished_runs', checking), patch.object(app, 'execute', executing):
            self.work()
        self.assertEqual(seen, ['正在核对已完成比赛 1/2', None])

    def test_pausing_while_the_finished_matches_are_checked(self):
        job = self.begin()
        self.stops[2] = ['/api/pause']
        self.work()
        self.resume()
        real = app.check_finished_runs

        def checking(*args):
            self.post('/api/pause', {'id': self.id})
            return real(*args)
        with patch.object(app, 'check_finished_runs', checking):
            self.work()
        self.assertEqual((job['status'], job['completed']), ('paused', 2))
        self.assertIsNone(app.WORKER['job'])
        self.resume()
        self.work()
        self.assertEqual((job['status'], self.played), ('complete', [1, 2, 3, 4]))

    def test_pausing_the_last_check_does_not_call_unchecked_matches_complete(self):
        job = self.begin()
        self.stops[3] = ['/api/pause']
        self.work()
        self.resume()
        asked, original = [], app.BackgroundCheck.finish

        def finish(check, cancelled):
            if not asked:
                asked.append(self.post('/api/pause', {'id': self.id}))
            return original(check, cancelled)

        # The background check waits until the pause, so matches are still owed one.
        waiting = threading.Event()
        def validate(*args):
            if threading.current_thread().name == 'fm27-resume-check':
                waiting.wait(5)
        with patch.object(desktop_resume, 'validate_saved_run', validate), patch.object(app.BackgroundCheck, 'finish', finish):
            threading.Timer(.5, waiting.set).start()
            self.work()
        self.assertEqual((job['status'], job['completed'], job['total']), ('paused', 4, 4))
        self.resume()
        self.work()
        self.assertEqual((job['status'], len(self.played)), ('complete', 4))

    def test_pause_is_offered_only_where_resume_works(self):
        job = self.begin()
        job['initial_state_policy'] = {'id': 'save-player-state-v1'}
        self.stops[1] = ['/api/pause']
        self.work()
        self.assertEqual((job['status'], job['pausable']), ('complete', False))

    def test_resuming_waits_until_the_paused_run_has_closed(self):
        job = self.begin()
        self.stops[1] = ['/api/pause']
        self.work()
        job['_runner'] = object()
        self.assertEqual(self.resume(409)['error'], '已有比赛运行中')
        del job['_runner']
        other = {**without_private(job), 'id': 'other', 'status': 'running', '_dir': job['_dir']}
        app.JOBS['other'] = other
        self.assertEqual(self.resume(409)['error'], '已有比赛运行中')

    def test_pausing_between_the_rounds_of_an_automatic_plan(self):
        """The plan is asked again after every round; a pause while it decides starts no further round."""
        for needed, status in (([('B', 9)], 'paused'), ([], 'complete')):
            job = self.begin()
            _, job, scenarios, seeds = self.submitted.pop(0)
            job['tactical_screen'] = {}
            rounds = iter([[('B', 1), ('B', 2)], needed])

            def table(runs, *_):
                needs = next(rounds)
                if runs:
                    self.post('/api/pause', {'id': self.id})
                return {'needs': needs, 'matches': len(runs)}
            job['_planned'] = type('Planned', (), {'lock': threading.Lock(), 'written': {'B'}, 'bases': [],
                                                   'scenario': lambda self, label: dict(scenarios)[label]})()
            with patch.object(app.tactical_analysis, 'planned', lambda _: True), \
                    patch.object(app.tactical_analysis, 'automatic_table', table), \
                    patch.object(app.tactical_analysis, 'supported', lambda _: True), \
                    patch.object(app.tactical_analysis, 'progress', lambda *_: ('round', 10, 8)), \
                    patch.object(app, 'update_metrics'), patch.object(app, 'refresh_table', create=True):
                job['tactical_screen'] = {'automatic': 1}
                app.execute(job, scenarios, seeds)
            self.assertEqual((job['status'], job['completed'], job.get('error')), (status, 2, None))


if __name__ == '__main__':
    unittest.main()
