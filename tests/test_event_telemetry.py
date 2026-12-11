from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from fm27_event_telemetry import goal_links


class GoalLinkTests(unittest.TestCase):
    def setUp(self):
        identity = dict(side=1, roster_index=9, person={'native_id': 777}, native_tick=500)
        self.marker = dict(identity, index=3, native_type=47)
        self.goal = dict(identity, index=4, native_type=1)
        self.shot = dict(side=1, roster_index=9, native_id=777, tick=578,
                         terminal=[112, 255, 7, 255, 255, 1], score_before=[0, 1])

    def test_delayed_shot_keeps_ledger_tick_and_corrects_score(self):
        earlier = dict(self.shot, tick=499, terminal=[100, 19, 0, 0, 0, 1], score_before=[0, 0])
        misses = goal_links([earlier, self.shot], [self.marker, self.goal], [0, 1])
        self.assertFalse(misses)
        self.assertFalse(earlier['goal'])
        self.assertTrue(self.shot['goal'])
        self.assertEqual(self.shot['score_before'], [0, 0])
        self.assertEqual(self.shot['goal_registry_tick'], 500)
        self.assertEqual(self.shot['tick'], 578)

    def test_companion_cannot_substitute_for_a_verified_shooter_and_score(self):
        for changed in ({'native_id': 778}, {'score_before': [0, 0]}, {'tick': 999},
                        {'terminal': [112, 19, 0, 0, 0, 1]}):
            with self.subTest(changed=changed):
                shot = dict(self.shot, **changed)
                self.assertTrue(goal_links([shot], [self.marker, self.goal], [0, 1]))
                self.assertFalse(shot['goal'])
        self.assertTrue(goal_links([self.shot], [self.goal], [0, 1]))
        duplicate = dict(self.shot, tick=579)
        self.assertTrue(goal_links([self.shot, duplicate], [self.marker, self.goal], [0, 1]))
        self.assertIsNone(self.shot['goal'])
        self.assertIsNone(duplicate['goal'])

    def test_own_goal_affects_score_without_claiming_a_shot(self):
        own_goal = dict(self.goal, index=1, native_tick=100, native_type=2)
        self.shot['score_before'] = [1, 1]
        misses = goal_links([self.shot], [self.marker, self.goal, own_goal], [1, 1])
        self.assertEqual(misses, [{'goal_id': 1, 'reason': 'own_goal_without_credited_shot'}])
        self.assertEqual(self.shot['score_before'], [1, 0])
        self.assertTrue(self.shot['goal'])
