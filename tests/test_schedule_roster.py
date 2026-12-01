"""Exercise suspension service and position-aware selection on a short schedule."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fm27_schedule_roster import (
    Fixture, RotationPolicy, Suspension, confirm_clearance, record_service, select_for_fixture,
)


class ScheduleRosterTests(unittest.TestCase):
    def setUp(self):
        self.league = Fixture("league-1", 51, 170)
        self.cup = Fixture("cup-1", 659, 170)
        self.next_league = Fixture("league-2", 51, 170)
        self.ban = Suspension("player-2-ban-1", 2, "competition", 51, 1)
        self.positions = ["GK", "DM"] + ["MC"] * 9
        self.roster = {uid: {"positions": {"mc": 20}, "ability": {"current": 100}}
                       for uid in range(1, 17)}
        self.roster[1]["positions"] = self.roster[12]["positions"] = {"gk": 20}
        self.roster[2]["positions"] = self.roster[13]["positions"] = {"dm": 20}
        self.observed = {uid: (None, False) for uid in self.roster}

    def lineup(self, fixture, bans, **options):
        return select_for_fixture(
            self.roster, self.positions, fixture, bans, self.observed, coverage=True,
            saved_starters=list(range(1, 12)), saved_bench=[14, 15, 16, 13, 12],
            bench_limit=3, **options)

    def test_league_ban_is_not_served_by_cup_and_return_is_idempotent(self):
        active = (self.ban,)
        blocked = self.lineup(self.league, active)
        self.assertNotIn(2, blocked["starters"] + blocked["bench"])
        self.assertEqual(blocked["starters"][1], 13)
        self.assertEqual(blocked["changes"][0]["reason"], "suspension")
        self.assertEqual(blocked["bench"][0], 12)

        self.assertEqual(self.lineup(self.cup, active)["starters"][1], 2)
        self.assertEqual(record_service(active, self.cup, [], completed=True), active)
        with self.assertRaises(ValueError):
            record_service(active, self.cup, [self.ban.key], completed=True)
        with self.assertRaises(ValueError):
            record_service(active, self.league, [self.ban.key], completed=False)
        served = record_service(active, self.league, [self.ban.key], completed=True)
        self.assertEqual(served[0].matches_left, 0)
        self.assertEqual(record_service(served, self.league, [self.ban.key], completed=True), served)
        self.assertEqual(self.lineup(self.next_league, served)["starters"][1], 2)

    def test_unknown_length_does_not_imply_clearance(self):
        ban = Suspension(self.ban.key, 2, "competition", 51, None)
        served = record_service((ban,), self.league, [ban.key], completed=True)
        self.assertIsNone(served[0].matches_left)
        selected = self.lineup(self.next_league, served)
        self.assertIn(2, selected["unknown_uids"])
        self.assertNotIn(2, selected["starters"] + selected["bench"])
        self.observed[2] = (False, False)
        self.assertEqual(self.lineup(self.next_league, served)["starters"][1], 2)
        self.observed[2] = (None, False)
        cleared = confirm_clearance(served, [ban.key])
        self.assertEqual(self.lineup(self.next_league, cleared)["starters"][1], 2)

    def test_returning_player_can_be_rotated_to_bench(self):
        served = record_service((self.ban,), self.league, [self.ban.key], completed=True)
        selected = self.lineup(self.next_league, served, rotation=RotationPolicy(75, 60),
                               workload={2: (90, 45), 13: (20, 45)})
        self.assertEqual(selected["starters"][1], 13)
        self.assertIn(2, selected["bench"])
        self.assertEqual(selected["changes"][0]["reason"], "rotation")

    def test_injury_filters_both_xi_and_bench(self):
        self.observed[2] = (False, True)
        self.observed[12] = (False, True)
        selected = self.lineup(self.league, ())
        self.assertEqual(selected["starters"][1], 13)
        self.assertEqual(selected["changes"][0]["reason"], "injury")
        self.assertTrue({2, 12}.isdisjoint(selected["starters"] + selected["bench"]))
