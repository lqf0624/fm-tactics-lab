import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from simulate_season import coach_change_as_of


class ManagementDates(unittest.TestCase):
    def test_same_club_and_effective_date(self):
        changes=[
            dict(club_uid=10,date="2027-08-15",mode="vacant"),
            dict(club_uid=20,date="2027-08-20",mode="preset"),
            dict(club_uid=10,date="2027-09-20",mode="preset",preset_index=4),
        ]
        self.assertEqual(coach_change_as_of(changes,10,"2027-08-14"),{})
        self.assertEqual(coach_change_as_of(changes,10,"2027-08-15"),changes[0])
        self.assertEqual(coach_change_as_of(changes,10,"2027-09-19"),changes[0])
        self.assertEqual(coach_change_as_of(changes,10,"2027-09-20"),changes[2])
        self.assertEqual(coach_change_as_of(changes,20,"2027-09-21"),changes[1])
