"""A changed role carries the duty the game writes beside that role."""
import copy
import unittest
import unittest.mock

from server_inputs import app
import desktop_role_duty as role_duty
import desktop_tactical_analysis as tactical

SCENARIO = app.validate_scenario(copy.deepcopy(app.DEFAULT))


def moved(app, side, phase, slot, cell, position, role):
    """A cell with a new position and role, as the labs make it."""
    change = dict(copy.deepcopy(cell), position=position)
    role_duty.give(change, role)
    return change, tactical.reset_for_role(app, side, phase, slot, change)


def cells(scenario=SCENARIO, side=0):
    return scenario['teams'][side]['phases']


class RoleDuty(unittest.TestCase):
    def assert_own(self, cell):
        self.assertIn(cell['role'], role_duty.DUTIES)
        self.assertEqual(cell['duty'], role_duty.DUTIES[cell['role']], cell['role'])

    def test_table(self):
        self.assertEqual(set(app.ROLES), set(role_duty.DUTIES))
        self.assertLessEqual(set(role_duty.DUTIES.values()), {'2097152', '4194304', '8388608'})
        self.assertEqual(app.CATALOG['role_duties'], role_duty.DUTIES)
        for phase in (0, 1):
            for team in (0, 1):
                for cell in cells(side=team)[phase]:
                    self.assertEqual(cell['duty'], role_duty.of(cell['role']))

    def test_role_lab_and_position_lab(self):
        found = list(tactical.candidates(app, SCENARIO, 0, 'role', (0, 1), range(11), (), None, None))
        self.assertGreater(len(found), 20)
        for option in found:
            self.assert_own(option['cell'])
        moved, _ = tactical.position_candidates(app, SCENARIO, 0, 0, 5, ['DMR', 'MCR', 'AMR'])
        self.assertTrue(moved)
        for option in moved:
            self.assert_own(option['cell'])

    def test_validate_and_repair(self):
        raw = copy.deepcopy(SCENARIO)
        cell = cells(raw)[1][1]
        cell['role'] = next(r for r in app.role_options(cells(raw)[1], 1, cell['position']) if r != cell['role'])
        for key in cell['instructions']:
            cell['instructions'][key] = 0
        del cell['duty']
        self.assert_own(cells(app.validate_scenario(raw))[1][1])
        cell['role'] = 'OPWinger'  # not offered to this position
        cell['duty'] = role_duty.of('OPWinger')
        fixed = cells(app.repair_saved_scenario(raw)['scenario'])[1][1]
        self.assertNotEqual(fixed['role'], 'OPWinger')
        self.assert_own(fixed)

    def test_deep_lying_playmaker_locks(self):
        """With duty 0 the app offered this role an instruction that the game fixes for it."""
        start = copy.deepcopy(cells()[0][5])
        start['position'] = 'DMC'
        wrong = app.cell_policy(0, 0, 5, dict(start, role='DeepLyingPlaymaker', duty='0'))
        right = app.CATALOG['pi_policies']['0:DMC:DeepLyingPlaymaker:4194304'][app.CATALOG['pi_policy_version']]
        value = next(i for i in range(43) if wrong[i] != right[i])
        self.assertEqual((wrong[value], right[value]), ('0', '3'))
        group = next(g for g in app.PIS.values() if any(o['id'] == value for o in g['options']))
        self.assertEqual(group['id'], 8)
        start['instructions']['8'] = value
        changed, adjustments = moved(app, 0, 0, 5, start, 'DMC', 'DeepLyingPlaymaker')
        self.assertEqual(changed['instructions']['8'], 0)
        self.assertIn(group['label'], adjustments)
        self.assertEqual(app.cell_policy(0, 0, 5, changed), right)

    @unittest.mock.patch.dict(role_duty.DUTIES)
    def test_unknown_role(self):
        """Only a safeguard: the table names every role of this game version."""
        del role_duty.DUTIES['HalfBack']
        start = copy.deepcopy(cells()[0][5])
        changed, _ = moved(app, 0, 0, 5, start, 'DMC', 'HalfBack')
        self.assertEqual(changed['duty'], '0')
        scenario = copy.deepcopy(SCENARIO)
        cells(scenario)[0][5] = changed
        self.assertEqual(role_duty.unknown([scenario]), ['HalfBack'])
        self.assertEqual(role_duty.unknown([SCENARIO], {'options': [{'kind': 'cell', 'role': 'HalfBack'}]}), ['HalfBack'])
        self.assertEqual(role_duty.unknown([SCENARIO]), [])
        kept = dict(start, role='HalfBack', duty='2097152')  # as a tactic file could bring it
        role_duty.give(kept, 'HalfBack')
        self.assertEqual(kept['duty'], '2097152')

    def test_export_read_back(self):
        """Written and read by the game's own code; no match is played."""
        scenario = copy.deepcopy(SCENARIO)
        phases = cells(scenario)
        want = {}
        for phase in (0, 1):
            for slot in range(1, 11):
                cell = phases[phase][slot]
                role = next((r for r in app.role_options(phases[phase], phase, cell['position'])
                             if r != cell['role']), None)
                if role:
                    phases[phase][slot], _ = moved(app, 0, phase, slot, cell, cell['position'], role)
                    want[phase, slot] = role
        self.assertGreater(len(want), 12)
        result = app.export_fmf({'side': 0, 'scenario': scenario, 'name': 'duty'})
        payload = result.get('file_base64') or result.get('base64')
        back = app.import_fmf({'side': 0, 'scenario': copy.deepcopy(SCENARIO), 'file_base64': payload})['scenario']
        for (phase, slot), role in want.items():
            cell = next(c for c in cells(back)[phase] if c['position'] == phases[phase][slot]['position'])
            self.assertEqual((cell['role'], cell['duty']), (role, role_duty.DUTIES[role]))


if __name__ == '__main__':
    unittest.main()
