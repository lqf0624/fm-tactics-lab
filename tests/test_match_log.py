"""Experiments saved as a small file and a log of matches: crashes at every step, damage, and later changes."""
import bisect
import copy
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from server_inputs import app, scenario
import desktop_match_log as log
import desktop_resume
import desktop_storage as storage
import fm27_tactic_pool as pools
from test_history import HistoryCase, match, without_private


class Crash(BaseException):
    pass


def accept(job, run):
    """Take a finished match as execute() does."""
    run['sequence'] = len(job['runs']) + 1
    bisect.insort(job['runs'], run, key=lambda r: (r['seed'], r['variant']))
    job['completed'] = len(job['runs'])


class MatchLogCase(HistoryCase):
    def new(self, seeds=(5, 3, 9), name='one', status='running', **changes):
        folder = self.runs / name
        folder.mkdir()
        job = {'id': name, 'status': status, 'completed': 0, 'total': 9, 'created': 5, 'name': name, 'metrics': {'B': {'n': 3}},
               'session_diagnostics': [1], 'runs': [], 'failures': [], 'output_dir': str(folder), '_dir': folder, **changes}
        (folder / 'provenance.json').write_text('{"seeds": [1, 2, 3]}', encoding='utf8')
        for seed in seeds:
            accept(job, match(seed, 0, folder))
        app.JOBS[name] = job
        app.persist(job)
        return folder, job

    def saved(self, folder):
        """The experiment on disk as a fresh start reads it, whole."""
        job = log.load(folder)
        runs, state = log.read_runs(folder, job['_log'], True)
        self.assertEqual(state['records'], job['_log']['records'])
        return {**without_private(job), 'runs': runs}


class MatchLogTests(MatchLogCase):
    def test_matches_are_written_once_and_read_back_whole(self):
        folder, job = self.new()
        first = (folder / log.LOG).read_bytes()
        app.persist(job)
        self.assertEqual((folder / log.LOG).read_bytes(), first)
        accept(job, match(4, 0, folder))
        accept(job, {'variant': 'A', 'seed': 4, 'log': 'x', 'result': {}, 'worker_pid': None, 'experimental_execution': None})
        app.persist(job)
        self.assertTrue((folder / log.LOG).read_bytes().startswith(first))
        self.assertEqual(self.saved(folder), without_private(job))
        self.assertEqual([run['seed'] for run in job['runs']], [3, 4, 4, 5, 9])
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.suffix != '.jsonl'),
                         ['experiment.json', 'matches.log', 'provenance.json'])

    def test_opening_exporting_and_renaming(self):
        folder, job = self.new(status='complete')
        self.start()
        listed = self.get('/api/jobs?brief=1')
        self.assertNotIn('match_log', listed[0])
        self.assertNotIn('runs', app.JOBS['one'])
        before = (folder / log.LOG).stat()
        self.post('/api/jobs/rename', {'id': 'one', 'name': 'Renamed'})
        self.assertNotIn('runs', app.JOBS['one'])
        opened = self.get('/api/jobs/one')
        self.assertEqual(opened['runs'], [storage.page_run(run) for run in job['runs']])
        self.assertEqual(len(self.get('/api/jobs/one?progress=1')['runs_delta']), 2)
        self.assertEqual(self.get('/api/jobs/one/export')['summary'], {**without_private(job), 'name': 'Renamed'})
        self.assertEqual((folder / log.LOG).stat().st_mtime_ns, before.st_mtime_ns)
        self.start()
        self.assertEqual(self.get('/api/jobs/one/export')['summary'], {**without_private(job), 'name': 'Renamed'})

    def test_a_crash_at_every_step_leaves_the_last_or_the_new_save(self):
        steps = 0
        for when in ('before', 'after'):
            for step in range(1, 50):
                app.JOBS.clear()
                folder, job = self.new(name=f'{when}{step}')
                old = self.saved(folder)
                for seed in (1, 7):
                    accept(job, match(seed, 0, folder))
                calls = []

                def crashing(function):
                    def call(*values, **options):
                        calls.append(function.__name__)
                        number = len(calls)
                        if number == step and when == 'before':
                            raise Crash
                        result = function(*values, **options)
                        if number == step:
                            if function.__name__ == 'open':
                                os.close(result)
                            raise Crash
                        return result
                    return call
                try:
                    with patch.object(os, 'open', crashing(os.open)), patch.object(os, 'fsync', crashing(os.fsync)), \
                            patch.object(os, 'replace', crashing(os.replace)), \
                            patch.object(storage.tempfile, 'NamedTemporaryFile', crashing(storage.tempfile.NamedTemporaryFile)):
                        app.persist(job)
                except Crash:
                    pass
                else:
                    break
                steps += 1
                # The new matches count only from the moment they are flushed and named by experiment.json.
                published = (folder / log.PENDING).exists() or calls.count('replace') == 2 and when == 'after'
                self.assertIn(calls, [['open', 'fsync', 'NamedTemporaryFile', 'open', 'fsync', 'replace', 'replace'][:len(calls)],
                                      ['open', 'fsync', 'NamedTemporaryFile', 'fsync', 'replace', 'replace'][:len(calls)]])
                self.start()
                self.assertEqual(self.saved(folder), without_private(job) if published else old, (when, step))
                # Go on after the crash: the matches not counted are played again.
                again = app.JOBS[job['id']]
                app.load_runs(again)
                done = {run['seed'] for run in again['runs']}
                self.assertEqual(done, {3, 5, 9, 1, 7} if published else {3, 5, 9})
                for seed in {7, 1, 8} - done:
                    accept(again, match(seed, 0, folder))
                app.persist(again)
                self.assertEqual([run['seed'] for run in self.saved(folder)['runs']], [1, 3, 5, 7, 8, 9])
                self.assertEqual(self.saved(folder), without_private(again))
        self.assertGreaterEqual(steps, 14)

    def test_an_unfinished_record_after_the_counted_part_is_written_over(self):
        folder, job = self.new()
        counted = job['_log']['bytes']
        accept(job, match(1, 0, folder))
        accept(job, match(2, 0, folder))
        whole = copy.copy(job['_log'])
        whole = log._append(folder, whole, job['runs'])
        data = (folder / log.LOG).read_bytes()
        self.assertEqual(whole['bytes'], len(data))
        for end in range(counted, len(data) + 1, 37):
            (folder / log.LOG).write_bytes(data[:end])
            self.start()
            again = app.JOBS['one']
            app.load_runs(again)
            self.assertEqual((again['completed'], [r['seed'] for r in again['runs']]), (3, [3, 5, 9]))
            accept(again, match(2, 0, folder))
            log._append(folder, again['_log'], again['runs'])
            self.assertLess((folder / log.LOG).stat().st_size, len(data))

    def test_a_torn_counted_tail_is_dropped_and_played_again(self):
        folder, job = self.new(status='complete', total=3)
        data, small = (folder / log.LOG).read_bytes(), (folder / log.EXPERIMENT).read_bytes()
        last = data.rindex(log.MARK)
        for torn in (data[:-1], data[:last + 5], data[:last], data[:-40] + bytes(40)):
            (folder / log.LOG).write_bytes(torn)
            (folder / log.EXPERIMENT).write_bytes(small)
            self.start()
            opened = self.get('/api/jobs/one')
            self.assertEqual((opened['completed'], opened['total'], opened['status']), (2, 3, 'interrupted'))
            self.assertEqual([run['seed'] for run in opened['runs']], [3, 5])
            again = app.JOBS['one']
            app.load_runs(again)
            accept(again, match(9, 0, folder))
            app.persist(again)
            self.assertEqual(self.saved(folder)['runs'], job['runs'])
            self.assertEqual((folder / log.LOG).read_bytes(), data)

    def test_damage_before_a_whole_record_is_reported_and_nothing_is_changed(self):
        folder, _ = self.new(status='complete')
        data = bytearray((folder / log.LOG).read_bytes())
        data[60] ^= 1
        (folder / log.LOG).write_bytes(data)
        self.start()
        for path in ('/api/jobs/one', '/api/jobs/one/export'):
            value, status, _ = app.TacticsApi(path).get()
            self.assertEqual(status, 500)
            self.assertIn('比赛记录已损坏', value['error'])
        self.assertEqual(app.JOBS['one']['completed'], 3)
        self.assertEqual((folder / log.LOG).read_bytes(), data)
        (folder / log.LOG).unlink()
        self.start()
        self.assertEqual(app.TacticsApi('/api/jobs/one').get()[1], 500)

    def test_a_match_is_never_saved_twice_or_left_out(self):
        folder, job = self.new()
        before = (folder / log.LOG).read_bytes()
        for runs in ([*job['runs'], match(1, 3)], [*job['runs'], match(1, 5)], job['runs'][:2]):
            with self.assertRaises(ValueError):
                app.persist({**job, 'runs': runs})
        self.assertEqual((folder / log.LOG).read_bytes(), before)

    def test_a_held_file_is_tried_again(self):
        folder, job = self.new()
        accept(job, match(1, 0, folder))
        timers = []

        class Timer:
            def __init__(self, seconds, function):
                timers.append(function)

            def start(self):
                pass
        for held in (patch.object(os, 'open', side_effect=PermissionError), patch.object(log, 'publish_summary', return_value=False)):
            with held, patch.object(app.threading, 'Timer', Timer):
                app.persist(job)
                timers.pop()()
                self.assertEqual(len(timers), 1)
            self.assertEqual(json.loads((folder / log.EXPERIMENT).read_text('utf8'))['match_log']['records'], 3)
        timers.pop()()
        self.assertEqual((timers, len(self.saved(folder)['runs'])), ([], 4))

    def test_a_failed_match_and_added_matches(self):
        folder, job = self.new()
        job['failures'].append({'variant': 'B', 'seed': 6, 'failed': True, 'errors': ['x']})
        job['status'] = 'error'
        app.persist(job)
        before = (folder / log.LOG).read_bytes()
        self.start()
        job = app.JOBS['one']
        self.assertEqual(job['failures'][0]['seed'], 6)
        app.load_runs(job)
        job.setdefault('failure_history', []).extend(job['failures'])
        job.update(failures=[], total=12, status='running')
        accept(job, match(6, 0, folder))
        app.persist(job)
        self.assertTrue((folder / log.LOG).read_bytes().startswith(before))
        self.assertEqual(self.saved(folder), without_private(job))

    def test_several_qualities_through_a_crash_a_failure_and_added_matches(self):
        """The real run loop with a stand-in engine, in the new format, with the service restarted at every stop."""
        value = scenario()
        value['away_tactic_pool'] = pools.normalize({'enabled': True, 'entries': [
            pools.entry_from_team(scenario()['teams'][1], name) for name in ('Mix 1', 'Mix 2')]})
        reply = self.post('/api/run', {'scenario': value, 'reference': scenario('Other', 2), 'matchups': ['underdog', 'favourite'],
                                       'home_away': True, 'workers': 1, 'seed_mode': 'fixed', 'first_seed': 3, 'count': 2,
                                       'event_details': False}, 202)
        name, played, stop = reply['id'], [], {}
        test = self

        class Runner:
            counted_sessions = True

            def __init__(self, *args, **kwargs):
                self.stop = app.threading.Event()

            def cancel(self):
                self.stop.set()

            def run(self, tasks, result, progress):
                for number, task in enumerate(tasks):
                    if number == stop.get('at'):
                        if stop['how'] == 'crash':
                            app.persist = lambda job: None  # a killed service saves nothing more
                            raise Crash
                        return result({'variant': task['variant'], 'seed': task['seed'], 'failed': True, 'errors': ['x']})
                    test.assertEqual(task['config'].read_bytes(), app.encode_scenario(task['scenario']))
                    played.append((task['variant'], task['seed']))
                    run = match(task['seed'], 0, variant=task['variant'])
                    task['path'].write_text(f"log {task['seed']}", encoding='utf8')
                    teams = [{'xg': 1, 'possession': .5, 'shots': 9, 'completed_passes': 5, 'passes': 10}] * 2
                    result({**run, 'log': task['path'].name, 'statistics': {'teams': teams}})

        def play(at=None, how=None):
            stop.update(at=at, how=how)
            function, *values = self.submitted.pop()
            try:
                function(*values)
            except Crash:
                pass
            self.assertFalse(self.submitted)

        def restart(status, failures=0):
            self.start()
            opened = self.get('/api/jobs/' + name)
            self.assertEqual((opened['status'], len(opened['failures']), opened['total']), (status, failures, 16))
            self.assertEqual([row['id'] for row in opened['run_conditions']['matchups']], ['underdog', 'favourite'])
            self.assertNotIn('runs', app.JOBS[name])
            return app.JOBS[name]

        with patch.object(app, 'DesktopWarmRunner', Runner), patch.object(desktop_resume, 'validate_saved_run'):
            # A crash of the whole service: only what the last save counted is there; the rest is played again.
            with patch.object(app, 'persist', app.persist):
                play(5, 'crash')
            saved = restart('interrupted')['completed']
            self.assertIn(saved, range(1, 6))  # on a slow computer every match has its own save
            self.post('/api/resume', {'id': name, 'workers': 1}, 202)
            play(4, 'fail')
            job = restart('error', 1)
            self.assertEqual(job['completed'], saved + 4)
            failed = (job['failures'][0]['variant'], job['failures'][0]['seed'])
            self.assertNotIn(failed, played)
            # The retry plays the failed match and every other missing one, to the end.
            self.post('/api/resume', {'id': name, 'workers': 1}, 202)
            play()
            job = restart('complete')
            self.assertIn(failed, played)
            self.assertEqual((job['completed'], len(job['failure_history'])), (16, 1))
        self.assertEqual((len(played), len(set(played))), (16 + 5 - saved, 16))
        folder = job['_dir']
        self.assertFalse(list(folder.glob('summary*')))
        self.assertEqual((job['metrics']['A']['n'], job['metrics']['B']['n'], job['paired']['n']), (8, 8, 8))
        package = self.get(f'/api/jobs/{name}/export')
        self.assertEqual(sorted((r['variant'], r['seed']) for r in package['summary']['runs']), sorted(set(played)))
        self.assertEqual(sorted(r['sequence'] for r in package['summary']['runs']), list(range(1, 17)))
        self.assertEqual(len(package['scenarios']), 8)
        # Matches added later go on the same log.
        before = (folder / log.LOG).read_bytes()
        app.load_runs(job)
        job.update(total=17)
        accept(job, match(99, 0, folder, variant=job['runs'][0]['variant']))
        app.persist(job)
        self.assertTrue((folder / log.LOG).read_bytes().startswith(before))
        self.start()
        self.assertEqual(len(self.get('/api/jobs/' + name)['runs']), 17)

    def test_resuming_checks_the_same_evidence(self):
        reply = self.post('/api/run', {'scenario': scenario(), 'workers': 1, 'seed_mode': 'fixed', 'first_seed': 3, 'count': 3}, 202)
        job = app.JOBS[reply['id']]
        folder = job['_dir']
        for seed in (4, 3):
            accept(job, match(seed, 0, folder))
        job['status'] = 'running'
        app.persist(job)
        runs = copy.deepcopy(job['runs'])
        self.assertFalse(list(folder.glob('summary*')))
        self.start()
        job = app.JOBS[reply['id']]
        self.assertEqual((job['status'], job['completed']), ('interrupted', 2))
        self.submitted.clear()
        self.post('/api/resume', {'id': reply['id'], 'workers': 1}, 202)
        self.assertEqual(job['runs'], runs)
        _, resumed, scenarios, seeds, planned = self.submitted[0]
        with patch.object(desktop_resume, 'validate_saved_run') as validated:
            later = desktop_resume.check_finished_runs(resumed, dict(scenarios), planned, lambda *_: None)
            self.assertEqual((validated.call_count, [run['seed'] for _, run in later]), (1, [4]))
            (folder / '4.jsonl').write_text('changed', encoding='utf8')
            with self.assertRaises(ValueError):
                desktop_resume.check_finished_runs(resumed, dict(scenarios), planned, lambda *_: None)

    def test_deleting(self):
        folder, job = self.new(status='complete')
        for loaded in (True, False):
            if not loaded:
                self.start()

            def partly(directory):
                (directory / log.EXPERIMENT).unlink()
                (directory / log.LOG).unlink()
                raise OSError('in use')
            with patch.object(app.shutil, 'rmtree', partly):
                self.post('/api/jobs/delete', {'id': 'one'}, 500)
            self.assertEqual(self.saved(folder), without_private(job))
        self.post('/api/jobs/delete', {'id': 'one'})
        self.assertFalse(folder.exists())

    def test_an_earlier_version_does_not_see_the_experiment(self):
        folder, _ = self.new()
        # Builds up to 11 list the folders that hold one of these two files.
        self.assertEqual([p for name in ('summary.json', 'summary.pending.json') for p in self.runs.glob('*/' + name)], [])

    def test_experiments_of_both_formats_stand_side_by_side(self):
        old, before = self.save('old')
        self.new(name='new')
        self.start()
        self.assertEqual({row['id'] for row in self.get('/api/jobs?brief=1')}, {'old', 'new'})
        self.post('/api/jobs/rename', {'id': 'old', 'name': 'Renamed'})
        self.assertFalse(any((old / name).exists() for name in log.FILES))
        self.assertEqual(json.loads((old / 'summary.json').read_text('utf8'))['runs'], before['runs'])


@unittest.skipUnless(os.environ.get('FM27_HISTORY_SAMPLES'), 'FM27_HISTORY_SAMPLES names no folder of real summaries')
class RealSummaryTests(MatchLogCase):
    def test_real_experiments_are_the_same_in_both_formats(self):
        for path in sorted(Path(os.environ['FM27_HISTORY_SAMPLES']).glob('*.json')):
            with self.subTest(path=path.name):
                full = json.loads(path.read_text('utf8'))
                answers = []
                for new in (False, True):
                    folder = self.runs / 'sample'
                    folder.mkdir()
                    (folder / 'provenance.json').write_text('{}', encoding='utf8')
                    if new:
                        # As a run saves it: in parts, in the order the matches finished.
                        job = {**full, '_dir': folder, 'runs': []}
                        order = sorted(full['runs'], key=lambda run: run['sequence'])
                        for start in range(0, len(order), 3000):
                            job['runs'] = sorted(order[:start + 3000], key=lambda run: (run['seed'], run['variant']))
                            app.persist(job)
                    else:
                        shutil.copy(path, folder / 'summary.json')
                    self.start()
                    url = '/api/jobs/' + full['id']
                    answers.append([self.get('/api/jobs?brief=1'), self.get(url), self.get(url + '/export')])
                    shutil.rmtree(folder)
                self.assertEqual(*answers)
                self.assertEqual(answers[1][2]['summary']['runs'], full['runs'])


if __name__ == '__main__':
    unittest.main()
