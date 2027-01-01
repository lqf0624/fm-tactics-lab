import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import source_path
import desktop_resume as app


def crash(seed=1, text='原生会话退出 1，已完成 5/64'):
    return {'variant': 'A', 'seed': seed, 'failure_phase': 'native_session', 'errors': [text]}


class RestartTests(unittest.TestCase):
    def test_a_crash_is_replayed_once_and_kept_in_the_history(self):
        job, crashes = {'failures': [crash()]}, {}
        self.assertTrue(app.restart_after_crash(job, crashes))
        self.assertEqual((job['failures'], len(job['failure_history'])), ([], 1))
        job['failures'] = [crash()]
        self.assertFalse(app.restart_after_crash(job, crashes))
        self.assertEqual(len(job['failures']), 1)

    def test_other_failures_and_cancellation_stop_the_run(self):
        validation = {**crash(), 'failure_phase': 'postprocessing'}
        for job in ({'failures': [validation]}, {'failures': [crash(text='比赛引擎未连接到 Steam。')]},
                    {'failures': [crash()], '_cancel': True}, {'failures': []}):
            self.assertFalse(app.restart_after_crash(job, {}))


class FinishedRunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        runs = []
        for seed in range(3):
            path = self.folder/f'{seed}.jsonl'
            path.write_bytes(b'match %d' % seed)
            runs.append({'variant': 'A', 'seed': seed, 'log': path.name, 'result': seed,
                         'log_sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        self.job = {'_dir': self.folder, 'runs': runs}

    def check(self):
        with mock.patch.object(app, 'inspect_saved_run', side_effect=lambda d, run, s: {'result': run['result']}) as replay:
            return app.check_finished_runs(self.job, {'A': {}}, None, lambda done, total: None), replay.call_count

    def test_replays_one_match_per_tactic(self):
        later, replays = self.check()
        self.assertEqual(replays, 1)
        # The rest are owed a full validation, in order.
        self.assertEqual([(index, run['seed']) for index, run in later], [(1, 1), (2, 2)])

    def test_matches_validated_on_an_earlier_resume_are_not_owed_again(self):
        self.job['validated_runs'] = 2
        self.assertEqual([index for index, _ in self.check()[0]], [2])
        self.job['validated_runs'] = 3
        self.assertEqual(self.check(), ([], 1))

    def background(self, inspect, hurry=True):
        import threading
        later = self.check()[0]
        stopped = []
        with mock.patch.object(app, 'inspect_saved_run', side_effect=inspect):
            check = app.BackgroundCheck(self.job, {'A': {}}, None, later, threading.RLock(), lambda: stopped.append(1)).start()
            error = check.finish(cancelled=not hurry)
        return check, error, stopped

    def test_the_background_check_validates_the_rest_and_records_it(self):
        check, error, stopped = self.background(lambda d, run, s: {'result': run['result']})
        self.assertEqual((error, stopped, check.done), (None, [], 2))
        self.assertEqual(self.job['validated_runs'], 3)
        self.assertNotIn('resume_check', self.job)
        # Nothing is owed on the next resume.
        self.assertEqual(self.check()[0], [])

    def test_a_result_that_disagrees_stops_the_experiment_and_names_the_match(self):
        check, error, stopped = self.background(lambda d, run, s: {'result': run['result'] if run['seed'] != 2 else 'other'})
        self.assertIn('A · 种子 2', error)
        self.assertEqual(stopped, [1])
        self.assertNotIn('validated_runs', self.job)

    def test_a_cancelled_check_keeps_what_it_checked(self):
        import threading
        release, entered = threading.Event(), threading.Event()
        def inspect(d, run, s):
            if run['seed'] == 2:
                entered.set()
                release.wait(5)
            return {'result': run['result']}
        later = self.check()[0]
        with mock.patch.object(app, 'inspect_saved_run', side_effect=inspect):
            check = app.BackgroundCheck(self.job, {'A': {}}, None, later, threading.RLock(), lambda: None).start()
            entered.wait(5)
            self.assertEqual(self.job['resume_check'], {'done': 1, 'total': 2})
            check.cancelled = True
            release.set()
            self.assertIsNone(check.finish(cancelled=True))
        # The match in hand finished its check; a cancel between matches would leave it owed.
        self.assertIn(self.job['validated_runs'], (2, 3))
        self.job['validated_runs'] = 2
        self.assertEqual([index for index, _ in self.check()[0]], [2])

    def test_rejects_any_changed_log(self):
        (self.folder/'2.jsonl').write_bytes(b'edited')
        with self.assertRaises(ValueError):
            self.check()

    def test_cancel_stops_the_check(self):
        self.job['_cancel'] = True
        self.assertEqual(self.check(), (False, 0))
