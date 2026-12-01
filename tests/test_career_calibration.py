import copy
from datetime import date,timedelta
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import fm27_career_calibration as career


def snapshot(count):
    start=date(2028,8,1)
    games=[]
    for i in range(count):
        day=(start+timedelta(days=i*3)).isoformat()
        games.append(dict(date=day,kick_off_time='15:00:00',home_club_uid=1,away_club_uid=i+2,
                          home_team_slot=0,away_team_slot=0,competition_id=51,season_start_year=2028,
                          home_goals=1,away_goals=0,minutes={'10':90},kickoff={'10':dict(
                              condition=9300,fatigue_raw=65532,morale=min(20,7+i))}))
    return dict(as_of=day,build='FM',engine='native',identity=1,club=1,managers=['30'],source=str(count),
                warnings=[],league=51,league_season=2028,league_rounds={g['date']:i for i,g in enumerate(games,1)},
                games=games,other_games={},condition={'10':9300},medical=[],sanctions=[],bookings={'10':[count,count*90,0]})


class CareerTests(unittest.TestCase):
    def test_local_revisions_and_as_of(self):
        a,b=snapshot(5),snapshot(8)
        with tempfile.TemporaryDirectory() as root:
            first=career.update(root,'career',a)
            second=career.update(root,'career',b)
            self.assertEqual(career.update(root,'career',b),second)
            self.assertEqual(first['version'],1)
            self.assertEqual(second['metrics']['morale']['intervals'],7)
            self.assertEqual(len(second['comparisons']),9)
            self.assertTrue(second['profile']['morale_enabled'])
            self.assertFalse(career.for_gap(second['profile'],120)['morale_enabled'])
            d=dict(date=a['as_of'],source_sha256=a['source'],build='FM',clubs=[dict(uid=1,unique_id=1)],
                   managed=[dict(club_uid=1,manager_staff_uid=30)],fixtures=a['games'])
            self.assertEqual(career.load(root,'career',d,1,'native')['version'],1)
            with self.assertRaises(ValueError):
                career.load(root,'career',dict(d,date='2020-01-01'),1,'native')
            diverged=copy.deepcopy(b)
            diverged.update(as_of='2028-10-01',source='fork')
            diverged['games'][0]['away_goals']=2
            with self.assertRaises(ValueError):
                career.update(root,'career',diverged)
            updated=dict(b,build='FM-next',as_of='2028-10-02',source='new-version')
            self.assertEqual(career.update(root,'career',updated)['compared_against'],0)

    def test_missing_minutes_other_matches_and_missing_morale(self):
        snap=snapshot(3)
        snap['games'][0]['minutes']={}
        snap['other_games']={'10':[snap['games'][1]['date']]}
        g,other,*_=career.merged([snap])
        self.assertEqual(career.transitions(g,other,1),[])
        snap['other_games']={}
        snap['games'][1]['kickoff']['10']['morale']=None
        snap['medical']=snap['bookings']=None
        p,r=career.fit([snap],None,set())
        self.assertFalse(p['morale_enabled'])
        self.assertEqual(r['metrics']['morale']['players'],0)
        self.assertIsNone(r['metrics']['yellow']['per_90'])
        self.assertIsNone(r['metrics']['injury']['per_1000_player_hours'])

    def test_rules_and_actual_clearance_are_distinct_from_estimates(self):
        a,b=snapshot(4),snapshot(5)
        day=b['games'][-1]['date']
        b['sanctions']=[dict(uid='10',date=day,competition=51)]
        b['medical']=[dict(uid='10',kind='history',day=a['games'][0]['date'],match=True),
                      dict(uid='10',kind='typed',day='2028-10-11',match=False)]
        note=dict(source_sha256=b['source'],club=1,competition_rules={'2028/51':dict(source='游戏规则',thresholds=[[5,38,1]])})
        career.supplement(b,note)
        _,r=career.fit([a,b],None,set())
        self.assertEqual(r['metrics']['injury']['confirmed'],0)
        crossing,=r['metrics']['yellow']['crossings']
        self.assertEqual((crossing['before'],crossing['after'],crossing['rule_ban'],crossing['same_day_competition_ban']),(4,5,1,True))
        career.supplement(b,dict(note,clearances=[dict(uid=10,onset=a['games'][0]['date'],cleared=day,source='医疗界面')]))
        self.assertEqual(career.fit([a,b],None,set())[1]['metrics']['injury']['confirmed'],1)
        with self.assertRaises(ValueError):
            career.supplement(b,dict(note,source_sha256='different'))

    def test_new_snapshot_does_not_reuse_evaluated_holdout(self):
        a=snapshot(8)
        prior,first=career.fit([a],None,set())
        revised,second=career.fit([a],prior,set())
        self.assertTrue(first['metrics']['morale']['adopted'])
        self.assertFalse(second['metrics']['morale']['adopted'])
        self.assertEqual(prior,revised)

    def test_confirmed_injury_duration_can_replace_default(self):
        snap=snapshot(16)
        for game in snap['games'][:12]:
            day=game['date']
            snap['medical'].append(dict(kind='history',day=day,uid='10',match=True))
            snap.setdefault('clearances',[]).append(dict(uid=10,onset=day,
                cleared=(date.fromisoformat(day)+timedelta(days=2)).isoformat(),source='medical'))
        profile,report=career.fit([snap],None,set())
        self.assertTrue(report['metrics']['injury']['adopted'])
        self.assertEqual(profile['injury_days'],2)

    def test_supplemental_measurement_requires_real_fixture_and_matching_scale(self):
        snap=snapshot(2)
        game=snap['games'][0]
        del game['kickoff']
        note=dict(club=1,source_sha256=snap['source'],kickoffs=[dict(date=game['date'],competition=51,uid=10,
                  source='FM pre-match',values=dict(morale=12,fatigue_signed=-2))])
        career.supplement(snap,note)
        self.assertEqual(game['kickoff']['10'],dict(morale=12,condition=None,fatigue_raw=65534))
        note['kickoffs'][0]['values']['morale']=15
        with self.assertRaises(ValueError):
            career.supplement(snap,note)
