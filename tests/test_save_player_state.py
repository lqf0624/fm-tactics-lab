"""Verify that unknown inputs and original UID bindings survive the audit."""

import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import fm27_player_state as state


class SavePlayerStateTests(unittest.TestCase):
    def setUp(self):
        teams = [
            {"players": [{"source_uid": 1, "native_id": 100, "native_profile": {}, "name": "Home"}],
             "lineup": [0]},
            {"players": [{"source_uid": 2, "native_id": 200, "native_profile": {}, "name": "Away"}],
             "lineup": [0]},
        ]
        raw = {"1": {"condition": 9321}, "2": {"condition": 9432}}
        self.scenario = {"teams": teams, "save_player_state": state.normalize(raw, teams)}
        self.rows = []
        for stage in state.STAGES:
            players = []
            for uid, (side, slot, player) in state.roster(teams).items():
                values = dict.fromkeys(state.RAW_FIELDS, 0)
                values.update(condition=raw[str(uid)]["condition"], morale=14)
                players.append({"side": side, "slot": slot, "native_id": player["native_id"], **values})
            self.rows.append({"event": "native_player_state_snapshot", "stage": stage, "schema": 3,
                              "players": players})
        self.rows.append({"event": "natural_match_finished", "full_match_completed": True})

    def test_unknown_stays_unknown_during_native_comparison(self):
        self.rows[1]["players"][0]["condition"] = 9000
        player = state.collect(self.rows, self.scenario)["players"]["1"]
        self.assertIsNone(player["input"]["morale"])
        self.assertNotIn("morale", self.scenario["teams"][0]["players"][0]["native_profile"])
        self.assertEqual(player["applied"]["morale"], 14)
        self.assertEqual(player["prepared"]["condition"], 9000)

    def test_reject_wrong_uid_binding_and_missing_final_stage(self):
        swapped = copy.deepcopy(self.rows)
        swapped[0]["players"][0]["native_id"] = 200
        with self.assertRaises(ValueError):
            state.collect(swapped, self.scenario)
        with self.assertRaises(ValueError):
            state.collect(self.rows[:2] + self.rows[3:], self.scenario)

    def test_reject_wrong_write(self):
        self.rows[0]["players"][0]["condition"] = 10000
        with self.assertRaises(ValueError):
            state.collect(self.rows, self.scenario)

    def test_prepared_cohesion_is_not_projected_twice(self):
        for row in self.rows[:3]:
            row["schema"] = 4
        self.assertEqual(state.collect(self.rows, self.scenario)["schema"], 4)
        self.rows[1]["players"][0].update(team_cohesion=64, team_cohesion_raw=70)
        with self.assertRaises(ValueError):
            state.collect(self.rows, self.scenario)

    def test_favorable_fallback_applies_only_when_morale_is_unknown(self):
        self.scenario["save_player_state"]["2"]["morale"] = 8
        self.scenario["save_morale_fallback"] = True
        requested = self.scenario["save_player_state"]
        self.scenario["save_player_state"] = state.normalize(
            requested, self.scenario["teams"], morale_fallback=True)
        self.rows[0]["players"][0]["morale"] = state.FAVORABLE_MORALE
        self.rows[0]["players"][1]["morale"] = 8
        a, b = state.collect(self.rows, self.scenario)["players"].values()
        self.assertIsNone(a["input"]["morale"])
        self.assertEqual(a["defaults_applied"], {"morale": state.FAVORABLE_MORALE})
        self.assertEqual(self.scenario["teams"][0]["players"][0]["native_profile"]["morale"],
                         state.FAVORABLE_MORALE)
        self.assertEqual(b["input"]["morale"], 8)
        self.assertNotIn("defaults_applied", b)
        self.rows[0]["players"][0]["morale"] -= 1
        with self.assertRaises(ValueError):
            state.collect(self.rows, self.scenario)
