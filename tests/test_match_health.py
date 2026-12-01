import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fm27_match_events import _match_health, injury_distribution


class MatchHealthTests(unittest.TestCase):
    def setUp(self):
        self.player = {"native_id": 15, "side": 0, "roster_index": 1}
        self.marker = {"players": [self.player]}
        self.scenario = {"teams": [{"players": [dict(self.player, name="Player")]}, {"players": []}]}
        self.snapshots = [{"event": "native_live_condition", "clock": 0, "finished": False,
                           "players": [[0, 15, 965000], [1, 99, 900000]]},
                          {"event": "native_live_condition", "clock": 22700, "finished": True,
                           "players": [[1, 99, 999000], [0, 15, 820000]]}]
        self.incident = {"native_type": 6, "side": 0, "roster_index": 1, "person": self.player,
                         "nominal_minute": 90, "added_minute": 3}

    def check_health(self, registry):
        return _match_health(self.snapshots, self.marker, registry, self.scenario)

    def test_injury_frequency_counts_each_match_once_and_excludes_unknowns(self):
        samples = [[{"side": 0}, {"side": 0}, {"side": 1}], [], None]
        runs = [{"events": {"registered_match_injuries": x}} for x in samples]
        runs.append({"failed": True, "events": {"registered_match_injuries": []}})
        self.assertEqual(injury_distribution(runs), {
            "covered_matches": 2, "unknown_matches": 2, "matches_with_injury": 1,
            "matches_with_injury_by_side": [1, 1]})

    def test_condition_is_joined_by_uid_and_injury_keeps_added_time(self):
        result = self.check_health({"valid": True, "incidents": [self.incident]})
        self.assertEqual(result["live_condition"]["players"][0]["percent"], [96.5, 82.0])
        self.assertEqual(len(result["live_condition"]["players"]), 1)
        injury, = result["registered_match_injuries"]
        self.assertEqual((injury["native_id"], injury["added_minute"], injury["severity"]), (15, 3, None))

    def test_unverified_and_empty_are_distinct(self):
        self.assertIsNone(self.check_health(None)["registered_match_injuries"])
        self.assertEqual(self.check_health({"valid": True, "incidents": []})["registered_match_injuries"], [])
        invalid = dict(self.incident, roster_index=9)
        self.assertIsNone(self.check_health({"valid": True, "incidents": [invalid]})["registered_match_injuries"])
        self.assertEqual(_match_health([], self.marker, None, self.scenario), {})
