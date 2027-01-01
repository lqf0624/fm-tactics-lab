"""Duty 0 from older versions is corrected where a tactic is loaded, and nowhere else."""
import copy
import json
import unittest
from unittest.mock import patch

from server_inputs import app, scenario
import desktop_role_duty as role_duty
import fm27_tactic_pool
from test_history import HistoryCase


def old(changes=((0, 0, 5), (0, 1, 3), (1, 0, 7)), **more):
    """A tactic whose given slots (side, phase, slot) carry duty 0."""
    value = scenario('Old', **more)
    for side, phase, slot in changes:
        value['teams'][side]['phases'][phase][slot]['duty'] = '0'
    return value


def duties(value):
    return [cell['duty'] for team in value['teams'] for cells in team['phases'] for cell in cells]


def corrected(value):
    value = copy.deepcopy(value)
    for team in value['teams']:
        for cells in team['phases']:
            for cell in cells:
                if cell['duty'] == '0':
                    cell['duty'] = role_duty.DUTIES[cell['role']]
    return value


def locked_cell(value):
    """Put a player instruction in a slot that duty 0 allows and the role's own duty does not."""
    cells = value['teams'][0]['phases'][0]
    cell = cells[5]
    for c in cells:
        if c is not cell and c['position'] == 'DMC':
            c['position'] = cell['position']
    cell.update(position='DMC', role='DeepLyingPlaymaker', duty='0')
    wrong = app.cell_policy(0, 0, 5, cell)
    right = app.cell_policy(0, 0, 5, dict(cell, duty='4194304'))
    choice = next(i for i in range(43) if wrong[i] == '0' != right[i])
    group = next(g for g in app.PIS.values() if any(o['id'] == choice for o in g['options']))
    cell['instructions'][str(group['id'])] = choice
    return str(group['id'])


class OldDuties(HistoryCase):
    def load(self, value, path='/api/validate'):
        return self.post(path, value)

    def test_import_of_a_whole_file(self):
        value = old()
        for path in ('/api/validate', '/api/repair'):
            reply = self.load(value, path)
            self.assertEqual(reply['scenario'], corrected(value))
            self.assertEqual(len(reply['duty_correction']['roles']), 3)
            self.assertEqual(reply['duty_correction']['instructions'], [])
        packed = app.phase_inputs.pack(value, app.CATALOG)
        self.assertEqual(self.load(packed)['scenario'], corrected(value))
        self.assertNotIn('duty_correction', self.load(corrected(value)))

    def test_any_other_value_stays(self):
        value = scenario('Kept')
        for slot, duty in ((4, '33554432'), (5, '67108864'), (6, '17179869184'), (7, '8388608')):
            value['teams'][0]['phases'][0][slot]['duty'] = duty
        value['teams'][0]['phases'][1][2]['duty'] = '0'
        reply = self.load(value)
        self.assertEqual(reply['scenario'], corrected(value))
        self.assertEqual(len(reply['duty_correction']['roles']), 1)

    def test_an_instruction_the_duty_rules_out_is_reset_and_reported(self):
        value = old(())
        group = locked_cell(value)
        app.validate_scenario(copy.deepcopy(value))  # the older version accepted it
        reply = self.load(value)
        cell = reply['scenario']['teams'][0]['phases'][0][5]
        self.assertEqual((cell['duty'], cell['instructions'][group]), ('4194304', 0))
        self.assertEqual(len(reply['duty_correction']['instructions']), 1)
        self.assertEqual(reply['scenario']['rules'], 'game')

    def test_an_imported_tactic_still_counts_as_imported(self):
        value = old(())
        team = value['teams'][0]
        locked_cell(value)
        app.desktop_source_plans.sign(app, team)
        fixed = self.load(value)['scenario']['teams'][0]
        source = app.desktop_source_plans.baseline(app, fixed)
        self.assertEqual(source['phases'], fixed['phases'])
        self.assertEqual(fixed['phases'][0][5]['duty'], '4194304')

    def test_the_opponent_mix(self):
        value = old(())
        team = old(((1, 0, 4),))['teams'][1]
        value['away_tactic_pool'] = fm27_tactic_pool.normalize(
            {'enabled': True, 'entries': [fm27_tactic_pool.entry_from_team(team, 'Mix')]})
        reply = self.load(value)
        cell = reply['scenario']['away_tactic_pool']['entries'][0]['tactic']['phases'][0][4]
        self.assertEqual(cell['duty'], role_duty.DUTIES[cell['role']])
        self.assertEqual(len(reply['duty_correction']['roles']), 1)

    def test_library_load(self):
        """Tactics the app's library hands to the page, whatever stored them."""
        for path, name in (('/api/save/league-pool', 'import_league_tactics_pool'), ('/api/save/load', 'load_team')):
            data = {'id': 'x', 'league': 1, 'club_uid': 1, 'tactic_index': 0, 'scenario': scenario()}
            with patch.object(app.SAVE_LIBRARY, name, lambda *_: {'scenario': old(), 'source': {}}):
                reply = self.post(path, data)
            self.assertEqual(reply['scenario'], corrected(old()))
            self.assertEqual(len(reply['duty_correction']['roles']), 3)

    def test_tactic_file_written_by_an_older_version(self):
        """Written and read by the game's own code; no match is played."""
        value = old(((0, 0, 5), (0, 1, 3)))
        with patch.object(app.role_duty, 'correct', lambda _, data: (data, None)):  # as the older version wrote it
            file = app.export_fmf({'side': 0, 'scenario': value, 'name': 'old'})['file_base64']
        raw = app.import_fmf({'side': 0, 'scenario': scenario(), 'file_base64': file})['scenario']
        self.assertEqual(duties(raw).count('0'), 2)  # the file does carry it
        reply = self.post('/api/import-fmf', {'side': 0, 'scenario': scenario(), 'file_base64': file})
        self.assertEqual(reply['scenario']['teams'][0]['phases'], corrected(value)['teams'][0]['phases'])
        self.assertEqual(len(reply['duty_correction']['roles']), 2)
        self.assertNotIn('duty_correction', self.load(reply['scenario']))
        reply = self.post('/api/pool/import-fmf', {'scenario': scenario(), 'file_base64': file, 'name': 'Mix'})
        cells = reply['scenario']['away_tactic_pool']['entries'][0]['tactic']['phases']
        self.assertNotIn('0', [cell['duty'] for phase in cells for cell in phase])

    def run_old(self, **more):
        return self.post('/api/run', {'scenario': old(), 'workers': 1, 'seed_mode': 'fixed', 'first_seed': 3, 'count': 2, **more}, 202)

    def test_a_new_experiment(self):
        reply = self.run_old(reference=old(((0, 0, 6),)))
        self.assertEqual(len(reply['duty_correction']['roles']), 4)
        folder = app.JOBS[reply['id']]['_dir']
        for label in 'AB':
            stored = json.loads((folder / f'{label}.json').read_text('utf8'))
            self.assertNotIn('0', duties(stored))
            self.assertEqual((folder / f'{label}.bin').read_bytes(), app.encode_scenario(stored))

    def exported(self, reply, value):
        """What the game reads from a written file, before the app corrects anything."""
        back = app.import_fmf({'side': 0, 'scenario': scenario(), 'file_base64': reply['file_base64']})['scenario']
        want = corrected(value)['teams'][0]['phases']
        self.assertEqual(back['teams'][0]['phases'], want)
        self.assertNotIn('0', [cell['duty'] for cells in want for cell in cells])

    def test_exporting_a_tactic(self):
        """The export button, and the function every tactic file goes through (also the league export)."""
        value = old()
        value['teams'][0]['phases'][0][6]['duty'] = '67108864'  # not 0: stays, whatever the role
        for export in (lambda data: self.post('/api/export-fmf', data), app.export_fmf):
            data = {'side': 0, 'scenario': copy.deepcopy(value), 'name': 'x'}
            reply = export(data)
            self.exported(reply, value)
            self.assertGreaterEqual(len(reply['duty_correction']['roles']), 2)
            self.assertEqual(data['scenario'], value)
        self.assertEqual(len(reply['duty_correction']['roles']), 2)  # only the exported side
        self.assertNotIn('duty_correction', self.post('/api/export-fmf', {'side': 0, 'scenario': corrected(value)}))
        self.assertNotIn('duty_correction', app.export_fmf({'side': 0, 'scenario': old(((1, 0, 7),))}))

    def test_exporting_resets_an_instruction_the_duty_rules_out(self):
        value = old(())
        group = locked_cell(value)
        reply = app.export_fmf({'side': 0, 'scenario': value, 'name': 'x'})
        back = app.import_fmf({'side': 0, 'scenario': scenario(), 'file_base64': reply['file_base64']})['scenario']
        cell = back['teams'][0]['phases'][0][5]
        self.assertEqual((cell['role'], cell['duty'], cell['instructions'][group]), ('DeepLyingPlaymaker', '4194304', 0))
        self.assertEqual(len(reply['duty_correction']['instructions']), 1)

    def test_exporting_the_best_tactic(self):
        option = {'kind': 'team', 'group_id': app.best_mode.MENTALITY, 'value': 7, 'phase': None, 'slot': None}
        for one_file in (True, False):
            for base in (old(), corrected(old())):
                name = f"{one_file}{'0' in duties(base)}"
                settings = {'best': app.best_mode.VERSION, 'side': 0, 'options': [option]}
                screen = dict(tactical_screen=settings, tactical_report={'stage': 'done', 'best': {'options': [0]}})
                if one_file:
                    folder, _ = self.save(name, **screen)
                else:
                    folder = self.runs / name
                    folder.mkdir()
                    app.JOBS[name] = {'id': name, 'name': name, 'status': 'complete', 'completed': 0, 'total': 0, 'created': 5,
                                      'runs': [], '_dir': folder, **screen}
                    app.persist(app.JOBS[name])
                    self.assertTrue((folder / 'experiment.json').exists())
                (folder / 'base000.json').write_text(json.dumps(base), encoding='utf8')
                self.start()
                before = {path.name: path.read_bytes() for path in folder.iterdir()}
                reply = self.post('/api/jobs/best-tactic', {'id': name})
                self.exported(reply, base)
                self.assertEqual(len(reply.get('duty_correction', {}).get('roles', [])), 2 if '0' in duties(base) else 0)
                self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir()}, before)

    def test_an_old_experiment_resumes_on_its_own_inputs(self):
        with patch.object(app.role_duty, 'correct', lambda _, data: (data, None)):  # as the older version made it
            reply = self.run_old()
        job = app.JOBS[reply['id']]
        folder = job['_dir']
        job.update(status='interrupted')
        app.persist(job)
        saved = ('summary', 'experiment', 'matches')
        inputs = {path.name: path.read_bytes() for path in folder.iterdir() if not path.name.startswith(saved)}
        self.assertEqual(duties(json.loads(inputs['B.json'])).count('0'), 3)
        self.start()
        self.get('/api/jobs/' + reply['id'])
        self.submitted.clear()
        self.assertNotIn('duty_correction', self.post('/api/resume', {'id': reply['id'], 'workers': 1}, 202))
        self.assertEqual({name: (folder / name).read_bytes() for name in inputs}, inputs)
        played = dict(self.submitted[0][2])
        self.assertEqual(app.encode_scenario(played['B']), inputs['B.bin'])

    def test_notices_about_older_results_come_through_the_index(self):
        option = {'kind': 'cell', 'role': 'CentreBack', 'cell': {'role': 'CentreBack', 'duty': '0'}}
        settings = {'best': app.best_mode.VERSION, 'options': [option]}
        for name, screen in (('missing', settings), ('earlier', {'kind': 'role', 'options': [option], 'plan': {'version': -1}})):
            self.save(name, tactical_screen=screen, tactical_report={'stage': 'done'}, duty_unknown=['HalfBack'])
        for reads in (2, 0):  # first from the summaries, then from the index
            self.assertEqual(len(self.start()), reads)
            with patch.object(app, 'complete_table', lambda job: None):
                for name in ('missing', 'earlier'):
                    opened = self.get('/api/jobs/' + name)
                    self.assertTrue(opened['duty_missing'])
                    self.assertEqual(opened['duty_unknown'], ['HalfBack'])
                    supported = app.tactical_analysis.supported(app.JOBS[name]['tactical_screen'])
                    self.assertEqual('earlier_version' in opened, not supported)


del HistoryCase
if __name__ == '__main__':
    unittest.main()
