"""The matches of a saved experiment as the page receives them: compressed, whole and checked."""
import base64
import json
import unittest
from unittest.mock import patch

from server_inputs import app
import desktop_match_log as log
import desktop_storage as storage
from test_match_log import MatchLogCase


def unpacked(reply):
    runs = json.loads(storage.unpack_runs(reply['runs_packed']['data']))
    if reply['runs_packed']['finish_order']:
        runs.sort(key=lambda run: (run['seed'], run['variant']))
    return runs


class PackedMatches(MatchLogCase):
    def both(self):
        self.new(name='new', status='complete')
        app.persist(app.JOBS['new'])
        self.save('old')
        return 'new', 'old'

    def test_the_page_receives_the_same_reply(self):
        names = self.both()
        for _ in range(2):  # the second time from the derived file
            self.start()
            for name in names:
                with self.subTest(name=name):
                    packed = self.get(f'/api/jobs/{name}?packed=1')
                    self.assertNotIn('_page_runs', app.JOBS[name])
                    whole = self.get(f'/api/jobs/{name}')
                    runs = unpacked(packed)
                    self.assertEqual(len(runs), 3)
                    self.assertEqual(json.dumps(runs), json.dumps(whole.pop('runs')))
                    packed.pop('runs_packed')
                    self.assertEqual(packed, whole)

    def test_matches_in_memory_are_sent_as_before(self):
        for name in self.both():
            self.start()
            self.get(f'/api/jobs/{name}?packed=1')
            app.load_runs(app.JOBS[name])
            self.assertNotIn('_packed_runs', app.JOBS[name])
            reply = self.get(f'/api/jobs/{name}?packed=1')
            self.assertNotIn('runs_packed', reply)
            self.assertEqual(len(reply['runs']), 3)

    def test_a_log_and_an_export_work_after_a_packed_reply(self):
        for name in self.both():
            self.start()
            self.get(f'/api/jobs/{name}?packed=1')
            self.assertEqual(len(self.get(f'/api/jobs/{name}/export')['summary']['runs']), 3)
            run = app.held_runs(app.JOBS[name])[0]
            self.assertTrue(app.TacticsApi(f'/api/jobs/{name}/logs/{run["log"]}').get()[0])

    def test_damage_in_the_log_is_reported(self):
        self.both()
        path = app.JOBS['new']['_dir'] / log.LOG
        data = bytearray(path.read_bytes())
        data[log.HEAD.size + 5] ^= 1
        path.write_bytes(data)
        self.start()
        for query in ('?packed=1', ''):
            value, status, _ = app.TacticsApi('/api/jobs/new' + query).get()
            self.assertEqual(status, 500, value)

    def test_a_torn_tail_is_counted_out(self):
        self.both()
        path = app.JOBS['new']['_dir'] / log.LOG
        path.write_bytes(path.read_bytes()[:-3])
        self.start()
        reply = self.get('/api/jobs/new?packed=1')
        self.assertEqual((reply['status'], reply['completed'], len(unpacked(reply))), ('interrupted', 2, 2))

    def test_damage_in_the_derived_file_is_noticed(self):
        folder, _ = self.save('old')
        self.start()
        self.get('/api/jobs/old?packed=1')
        path = folder / storage.HISTORY_MATCHES
        good = path.read_text('utf8')
        saved = json.loads(good)
        raw = bytearray(base64.b64decode(saved['content']))
        raw[len(raw) // 2] ^= 1
        for content in (base64.b64encode(raw).decode(), saved['content'][:-8], '*', [], ''):
            for query in ('?packed=1', ''):
                with self.subTest(content=content[:9], query=query):
                    path.write_text(json.dumps({**saved, 'content': content}), encoding='utf8')
                    self.start()
                    reply = self.get('/api/jobs/old' + query)
                    self.assertEqual(len(unpacked(reply) if query else reply['runs']), 3)
                    self.assertEqual(path.read_text('utf8'), good)

    def test_a_table_is_still_worked_out_when_an_experiment_is_opened(self):
        self.save('old', tactical_screen={'kind': 'x'})
        self.start()
        with patch.object(app.tactical_analysis, 'supported', return_value=True), \
                patch.object(app, 'tactical_table', side_effect=lambda runs, _: {'matches': len(runs)}):
            reply = self.get('/api/jobs/old?packed=1')
        self.assertEqual(reply['tactical_report'], {'matches': 3})
        self.assertEqual(len(unpacked(reply)), 3)


if __name__ == '__main__':
    unittest.main()
