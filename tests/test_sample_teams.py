"""The built-in sample teams: every starter is familiar with the position they play."""
import copy
import struct
import unittest

from server_inputs import app
import fm27_tactic_pool as pools

GK = pools.POSITION_ATTRIBUTE_INDEX['GK']


def attribute_records(scenario):
    data = app.encode_scenario(app.validate_scenario(copy.deepcopy(scenario)))
    count = struct.unpack_from('<I', data, 8)[0]
    records = [struct.unpack_from('<5I', data, 12 + 20 * index) for index in range(count)]
    return {(side, player, attribute): value for kind, side, player, attribute, value in records if kind == 1}


class SampleTeams(unittest.TestCase):
    def test_starters_are_familiar_with_their_positions(self):
        for team in app.DEFAULT['teams']:
            for slot, index in enumerate(team['lineup']):
                attributes = team['players'][index]['attributes']
                for cells in team['phases']:
                    position = cells[slot]['position']
                    self.assertEqual(attributes[pools.POSITION_ATTRIBUTE_INDEX[position]], 20, (team['name'], slot, position))
                self.assertEqual(attributes[GK], 1 if slot else 20, (team['name'], slot))

    def test_only_starter_familiarity_differs_from_the_match_sample(self):
        for side, team in enumerate(app.DEFAULT['teams']):
            for index, player in enumerate(team['players']):
                native = app.NATIVE_ATTRIBUTES[side][index]
                self.assertEqual(player['attributes'][15:], native[15:])
                if index not in team['lineup']:
                    self.assertEqual(player['attributes'], native)

    def test_the_correction_reaches_the_engine(self):
        # The engine starts from the match sample, so the corrected values must be written.
        records = attribute_records(app.DEFAULT)
        expected = {(side, index, attribute): value
                    for side, team in enumerate(app.DEFAULT['teams'])
                    for index, player in enumerate(team['players'])
                    for attribute, value in enumerate(player['attributes'])
                    if value != app.NATIVE_ATTRIBUTES[side][index][attribute]}
        self.assertEqual(records, expected)
        self.assertEqual(records[0, 1, GK], 1)
        self.assertEqual(records[0, 7, GK], 1)
        self.assertEqual(records[1, 1, GK], 1)

    def test_the_unedited_match_sample_writes_no_attributes(self):
        scenario = copy.deepcopy(app.DEFAULT)
        for side, team in enumerate(scenario['teams']):
            for index, player in enumerate(team['players']):
                player['attributes'] = list(app.NATIVE_ATTRIBUTES[side][index])
        self.assertEqual(attribute_records(scenario), {})


if __name__ == '__main__':
    unittest.main()
