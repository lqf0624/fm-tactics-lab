"""Saved experiments: the list, opening, resuming and the derived files beside each summary."""
import copy
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server_inputs import app, scenario
import desktop_resume
import desktop_storage as storage

PLAYERS = [{'slot': i, 'overall': 60 + i, 'record_hex': '00' * 34, **({'input_ca': 130} if i < 5 else {})} for i in range(7)]


def match(seed, sequence, directory=None, variant='B'):
    log = f'{seed}.jsonl'
    if directory:
        (directory / log).write_text(f'log {seed}', encoding='utf8')
    return {'variant': variant, 'seed': seed, 'sequence': sequence, 'log': log, 'result': {'score': [seed % 3, 1]},
            'score_changes': [], 'elapsed_seconds': 1.5, 'attempts': 1, 'timings': {'x': 1}, 'worker_pid': 9,
            'log_sha256': hashlib.sha256(f'log {seed}'.encode()).hexdigest(),
            'experimental_execution': [{'side': side, 'players': copy.deepcopy(PLAYERS)} for side in (0, 1)]}


def without_private(job):
    return {key: value for key, value in job.items() if not key.startswith('_')}


class HistoryCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runs = Path(folder.name)
        self.submitted = []
        for patcher in (patch.object(app, 'RUNS', self.runs), patch.object(app, 'JOBS', {}),
                        patch.object(app, 'execution_available', lambda: True),
                        patch.object(app.POOL, 'submit', lambda *call: self.submitted.append(call)),
                        patch.object(app, 'own_child_processes'),
                        patch.object(app.desktop_engine, 'require_available'),
                        patch.dict(app.ENGINE_COMPATIBILITY, can_simulate=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self, name='one', status='complete', **changes):
        """An experiment as an earlier version left it: a summary and nothing derived."""
        folder = self.runs / name
        folder.mkdir()
        job = {'id': name, 'status': status, 'completed': 3, 'total': 4, 'created': 5, 'name': name, 'metrics': {'B': {'n': 3}},
               'session_diagnostics': [1], 'runs': [match(seed, seed, folder) for seed in (1, 2, 3)], 'finished': 6, **changes}
        (folder / 'summary.json').write_text(json.dumps(job, ensure_ascii=False), encoding='utf8')
        (folder / 'provenance.json').write_text('{"seeds": [1, 2, 3]}', encoding='utf8')
        return folder, job

    def start(self):
        """Start the service; returns the summaries it had to read whole."""
        app.JOBS.clear()
        read, original = [], storage.read_summary
        with patch.object(storage, 'read_summary', lambda path: read.append(path.parent.name) or original(path)):
            app.initialize_service()
        return read

    def get(self, path):
        value, status, _ = app.TacticsApi(path).get()
        self.assertEqual(status, 200, value)
        return value

    def post(self, path, data, status=200):
        value, code, _ = app.TacticsApi(path).post(data)
        self.assertEqual(code, status, value)
        return value


class HistoryTests(HistoryCase):
    def test_the_list_is_the_same_from_a_summary_and_from_its_index(self):
        self.save('old')
        _, job = self.save('new', created=7)
        self.assertEqual(sorted(self.start()), ['new', 'old'])
        first = self.get('/api/jobs?brief=1')
        self.assertEqual([row['id'] for row in first], ['old', 'new'])
        self.assertNotIn('runs', first[1])
        self.assertEqual(first[1]['metrics'], job['metrics'])
        self.assertEqual(self.start(), [])
        self.assertEqual(self.get('/api/jobs?brief=1'), first)
        self.assertTrue(all('runs' not in job and '_page_runs' not in job for job in app.JOBS.values()))

    def test_opening_reads_the_matches_and_sends_no_evidence(self):
        folder, job = self.save()
        before = (folder / 'summary.json').read_bytes()
        self.start()
        for _ in range(2):
            opened = self.get('/api/jobs/one')
            self.assertEqual(opened['runs'], [storage.page_run(run) for run in job['runs']])
            self.assertEqual(opened['metrics'], job['metrics'])
            self.assertNotIn('session_diagnostics', opened)
            self.start()
        run = opened['runs'][0]
        self.assertFalse(storage.EVIDENCE_FIELDS & set(run))
        self.assertEqual(run['experimental_execution'],
                         [{'players': [{'input_ca': 130, 'overall': 60}, {'input_ca': 130, 'overall': 64}]}] * 2)
        self.assertEqual(self.get('/api/jobs/one?progress=1')['runs_delta'], opened['runs'][1:])
        self.assertTrue(self.get('/api/jobs/one?progress=3')['runs_unchanged'])
        self.assertEqual(app.TacticsApi('/api/jobs/one/logs/2.jsonl').get()[0], b'log 2')
        self.assertEqual((folder / 'summary.json').read_bytes(), before)

    def test_the_export_and_a_rename_keep_every_field(self):
        folder, job = self.save()
        self.start()
        self.assertEqual(self.get('/api/jobs/one/export')['summary'], {**job, 'output_dir': str(folder)})
        self.assertEqual(self.post('/api/jobs/rename', {'id': 'one', 'name': 'Renamed'})['name'], 'Renamed')
        saved = json.loads((folder / 'summary.json').read_text('utf8'))
        self.assertEqual(saved, {**job, 'output_dir': str(folder), 'name': 'Renamed'})
        self.assertEqual(self.start(), [])
        self.assertEqual(app.JOBS['one']['name'], 'Renamed')

    def test_a_stale_or_damaged_index_is_made_again(self):
        folder, job = self.save()
        self.start()
        good = (folder / storage.HISTORY_INDEX).read_text('utf8')
        for damaged in ('', '{"summary":', '[]', '{"summary": [1, 2, 3], "content": {"id": "one"}}',
                        good.replace('"id":"one"', '"id":1'), good.replace('"content":{', '"content":{"runs":[],')):
            with self.subTest(damaged=damaged[:40]):
                (folder / storage.HISTORY_INDEX).write_text(damaged, encoding='utf8')
                self.assertEqual(self.start(), ['one'])
                self.assertEqual((folder / storage.HISTORY_INDEX).read_text('utf8'), good)
        (folder / storage.HISTORY_MATCHES).write_text('{', encoding='utf8')
        self.assertEqual(len(self.get('/api/jobs/one')['runs']), 3)
        job['runs'].pop()
        job['completed'] = 2
        (folder / 'summary.json').write_text(json.dumps(job), encoding='utf8')
        self.assertEqual(self.start(), ['one'])
        self.assertEqual(len(self.get('/api/jobs/one')['runs']), 2)
        # The same size at another time.
        os.utime(folder / 'summary.json', (1, 1))
        self.assertEqual(self.start(), ['one'])

    def test_an_experiment_opens_when_nothing_derived_can_be_written(self):
        self.save()
        with patch.object(storage, 'write_text_atomic', side_effect=OSError('full')):
            self.start()
            self.assertEqual(len(self.get('/api/jobs/one')['runs']), 3)

    def test_a_pending_summary_is_recovered(self):
        folder, job = self.save(status='running')
        newer = {**job, 'completed': 4, 'runs': [*job['runs'], match(4, 4, folder)]}
        self.start()
        (folder / 'summary.pending.json').write_text(json.dumps(newer), encoding='utf8')
        self.start()
        self.assertFalse((folder / 'summary.pending.json').exists())
        self.assertEqual(app.JOBS['one']['status'], 'interrupted')
        self.assertEqual(len(self.get('/api/jobs/one')['runs']), 4)
        # The older summary cannot be replaced yet: the pending one counts, whatever the index says.
        newest = {**newer, 'completed': 5, 'runs': [*newer['runs'], match(5, 5, folder)]}
        (folder / 'summary.pending.json').write_text(json.dumps(newest), encoding='utf8')
        with patch.object(storage, 'publish_summary', return_value=False), patch.object(app.threading, 'Timer'):
            self.start()
        self.assertEqual(len(app.JOBS['one']['runs']), 5)
        self.assertEqual(len(self.get('/api/jobs/one')['runs']), 5)
        self.assertEqual(json.loads((folder / 'summary.pending.json').read_text('utf8'))['runs'], newest['runs'])

    def test_an_interrupted_experiment_resumes_with_its_evidence(self):
        reply = self.post('/api/run', {'scenario': scenario(), 'workers': 1, 'seed_mode': 'fixed', 'first_seed': 3, 'count': 3}, 202)
        job = app.JOBS[reply['id']]
        folder = job['_dir']
        (folder / 'experiment.json').unlink()
        job.pop('_log')
        job.update(_one_file=True, status='running', completed=2, runs=[match(3, 1, folder), match(4, 2, folder)])
        app.persist(job)
        self.assertFalse((folder / storage.HISTORY_INDEX).exists())
        saved = json.loads((folder / 'summary.json').read_text('utf8'))
        for reads in ([folder.name], []):
            self.assertEqual(self.start(), reads)
            job = app.JOBS[reply['id']]
            self.assertEqual((job['status'], job['current'], job['active']), ('interrupted', None, []))
        self.assertEqual(json.loads((folder / 'summary.json').read_text('utf8')), saved)
        self.get('/api/jobs/' + reply['id'])
        self.submitted.clear()
        self.post('/api/resume', {'id': reply['id'], 'workers': 1}, 202)
        self.assertEqual(job['status'], 'queued')
        self.assertEqual(job['runs'], saved['runs'])
        self.assertEqual(json.loads((folder / 'summary.json').read_text('utf8'))['runs'], saved['runs'])
        function, resumed, scenarios, seeds, planned = self.submitted[0]
        self.assertIs(function, app.resume_checked)
        with patch.object(desktop_resume, 'validate_saved_run') as validated:
            later = desktop_resume.check_finished_runs(resumed, dict(scenarios), planned, lambda *_: None)
            self.assertEqual((validated.call_count, [run['seed'] for _, run in later]), (1, [4]))
            (folder / '4.jsonl').write_text('changed', encoding='utf8')
            with self.assertRaises(ValueError):
                desktop_resume.check_finished_runs(resumed, dict(scenarios), planned, lambda *_: None)

    def test_deleting(self):
        folder, job = self.save()
        self.start()

        def partly(directory):
            (directory / 'summary.json').unlink()
            raise OSError('in use')
        with patch.object(app.shutil, 'rmtree', partly):
            self.post('/api/jobs/delete', {'id': 'one'}, 500)
        self.assertEqual(json.loads((folder / 'summary.json').read_text('utf8')), job)
        self.assertEqual(len(self.get('/api/jobs/one')['runs']), 3)
        self.post('/api/jobs/delete', {'id': 'one'})
        self.assertFalse(folder.exists())
        self.assertEqual(app.JOBS, {})

    def test_a_record_that_cannot_be_read_is_reported(self):
        folder, _ = self.save()
        self.start()
        shutil.rmtree(folder)
        value, status, _ = app.TacticsApi('/api/jobs/one').get()
        self.assertEqual(status, 500)
        self.assertIn('无法读取实验记录', value['error'])


@unittest.skipUnless(os.environ.get('FM27_HISTORY_SAMPLES'), 'FM27_HISTORY_SAMPLES names no folder of real summaries')
class RealSummaryTests(HistoryCase):
    def test_real_experiments_open_with_the_same_results(self):
        for path in sorted(Path(os.environ['FM27_HISTORY_SAMPLES']).glob('*.json')):
            with self.subTest(path=path.name):
                folder = self.runs / path.stem
                folder.mkdir()
                shutil.copy(path, folder / 'summary.json')
                full = json.loads(path.read_text('utf8'))
                self.start()
                opened = self.get('/api/jobs/' + full['id'])
                self.assertEqual(opened['runs'], [storage.page_run(run) for run in full['runs']])
                for key in ('metrics', 'paired', 'distributions', 'tactical_report'):
                    self.assertEqual(opened.get(key), full.get(key), key)
                settings = full.get('tactical_screen')
                if settings and app.role_duty.missing(settings):
                    self.assertTrue(opened['duty_missing'])
                elif settings and app.tactical_analysis.supported(settings):
                    print(path.name, 'table recalculated')
                    self.assertEqual(app.tactical_table(opened['runs'], settings), app.tactical_table(full['runs'], settings))
                scenarios = [(label, None) for label in full['metrics']]
                if scenarios and not full.get('schedule') and not full.get('tactic_pool'):
                    again = copy.copy(full)
                    again['runs'] = opened['runs']
                    app.update_metrics(full, scenarios)
                    app.update_metrics(again, scenarios)
                    self.assertEqual({**again, 'runs': 0}, {**full, 'runs': 0})
                shutil.rmtree(folder)


if __name__ == '__main__':
    unittest.main()
