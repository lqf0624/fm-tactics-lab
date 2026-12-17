"""Unit tests for all five enhanced FM27 Tactics Lab modules (100% generic synthetic data)."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

import fm27_fmf
import fm27_fmf_offline
import desktop_tactical_analysis as ta
import desktop_enhanced_analytics as ea
import desktop_season_suite as ss


class TestOfflineFmf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cat_path = ROOT / 'src' / 'tactics_ui' / 'catalog.json'
        if not cat_path.is_file():
            raise unittest.SkipTest('catalog.json not present in src/tactics_ui')
        cls.catalog = json.loads(cat_path.read_text(encoding='utf8'))

    def _sample_team(self):
        ti = {str(g['id']): next((o['id'] for o in g['options'] if o['native_bit'] == 0), g['options'][0]['id'])
              for g in self.catalog['team_instructions']}
        # Set Mentality=6, Passing=Direct, Defensive Line=Lower, Prevent Crosses
        ti['1'] = 2019653698
        ti['9'] = 807423041
        ti['22'] = 1684615797
        empty_pi = {str(i): 0 for i in range(17)}
        ip = [
            {'position': 'GK',  'role': 'BallPlayingGoalkeeper', 'duty': '4194304', 'instructions': {**empty_pi, '7': 1}, 'target_player': 255, 'target_position': 0},
            {'position': 'DCR', 'role': 'BallPlayingCentreBack', 'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DCL', 'role': 'CentreBack',            'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DML', 'role': 'HalfBack',              'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DR',  'role': 'FullBack',              'duty': '4194304', 'instructions': {**empty_pi, '6': 19}, 'target_player': 255, 'target_position': 0},
            {'position': 'DMR', 'role': 'BoxToBoxMidfielder',    'duty': '4194304', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'AMC', 'role': 'AdvancedPlaymaker',     'duty': '8388608', 'instructions': {**empty_pi, '2': 13, '4': 24}, 'target_player': 255, 'target_position': 0},
            {'position': 'DL',  'role': 'WingBack',              'duty': '4194304', 'instructions': {**empty_pi, '0': 25, '6': 19, '10': 8}, 'target_player': 255, 'target_position': 0},
            {'position': 'AMR', 'role': 'InsideForward',         'duty': '8388608', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'AML', 'role': 'InsideForward',         'duty': '8388608', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'ST',  'role': 'CentreForward',         'duty': '8388608', 'instructions': {**empty_pi, '0': 27, '16': 41}, 'target_player': 255, 'target_position': 0},
        ]
        oop = [
            {'position': 'GK',  'role': 'OPSweeperKeeper',                    'duty': '8388608', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DCR', 'role': 'OPCentreBack',                       'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DCL', 'role': 'OPCentreBack',                       'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DML', 'role': 'OPScreeningDefensiveMidfielder',     'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DR',  'role': 'OPHoldingFullBack',                  'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'DMR', 'role': 'OPPressingDefensiveMidfielder',      'duty': '4194304', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'AMC', 'role': 'OPCentralOutletAttackingMidfielder', 'duty': '8388608', 'instructions': {**empty_pi, '13': 32}, 'target_player': 255, 'target_position': 0},
            {'position': 'DL',  'role': 'OPFullBack',                         'duty': '2097152', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'MR',  'role': 'OPWideMidfielder',                   'duty': '4194304', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'ML',  'role': 'OPWideMidfielder',                   'duty': '4194304', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
            {'position': 'ST',  'role': 'OPCentralOutletCentreForward',       'duty': '8388608', 'instructions': empty_pi, 'target_player': 255, 'target_position': 0},
        ]
        return {'name': 'Synthetic FC', 'tactic_name': 'Generic 4231 OOP4411', 'mentality': 6, 'instructions': ti, 'native_extra_team_bits': '0', 'phases': [ip, oop]}

    def test_offline_fmf_roundtrip(self):
        team = self._sample_team()
        plan = fm27_fmf_offline.encode_tac_plan(team, 'Generic Test', self.catalog)
        archive = fm27_fmf.tactics_archive(plan, 'Generic Test')
        unpacked = fm27_fmf.tactics_plan(archive)
        self.assertEqual(unpacked, plan)
        decoded = fm27_fmf_offline.decode_tac_plan(unpacked, self.catalog)
        self.assertEqual(decoded['tactic_name'], 'Generic Test')
        self.assertEqual(decoded['mentality'], 6)
        self.assertEqual(decoded['instructions'], team['instructions'])
        for ph in (0, 1):
            for i in range(11):
                self.assertEqual(decoded['phases'][ph][i]['position'], team['phases'][ph][i]['position'])
                self.assertEqual(decoded['phases'][ph][i]['role'], team['phases'][ph][i]['role'])
                self.assertEqual(decoded['phases'][ph][i]['instructions'], team['phases'][ph][i]['instructions'])


class TestConstraints(unittest.TestCase):
    def _fake_run(self, variant, seed, score, xg_pair, yellows_side0):
        cards = [{'card': 'yellow', 'player': {'side': 0, 'name': f'P{i}'}} for i in range(yellows_side0)]
        return {
            'variant': variant, 'seed': seed, 'verified': True,
            'result': {'score': score},
            'statistics': {'teams': [{'xg': xg_pair[0]}, {'xg': xg_pair[1]}]},
            'events': {'collected': True, 'cards': cards, 'goals': []},
        }

    def test_hard_and_soft_constraints(self):
        runs = [
            self._fake_run('B', 1, [1, 1], (1.2, 1.0), 1),
            self._fake_run('V0', 1, [2, 1], (1.8, 1.0), 4),  # wins, but 4 yellow cards!
            self._fake_run('V1', 1, [2, 1], (1.7, 0.9), 1),  # wins with only 1 yellow card!
        ]
        settings = {
            'exploration_seeds': [1], 'validation_seeds': [],
            'cases': [
                {'phase': 1, 'slot': None, 'group': '铲抢', 'option': '凶狠', 'entries': [{'baseline': 'B', 'variant': 'V0', 'side': 0, 'opponent': 'Opp'}]},
                {'phase': 1, 'slot': None, 'group': '铲抢', 'option': '标准', 'entries': [{'baseline': 'B', 'variant': 'V1', 'side': 0, 'opponent': 'Opp'}]},
            ],
            'constraints': {
                'hard': {'max_yellow_per_match': 2.0},
                'soft': {'points': 1.0, 'xg_diff': 0.35, 'yellow_penalty': 0.5, 'ga_penalty': 0.0, 'draw_penalty': 0.0},
            },
        }
        rows = ta.report(runs, settings)
        self.assertFalse(rows[0]['constraint_status']['passed'])
        self.assertTrue(rows[1]['constraint_status']['passed'])
        self.assertGreater(rows[1]['constraint_status']['composite_score'], rows[0]['constraint_status']['composite_score'])
        # Without constraints, shortlist uses pure points/xG; with constraints, passing candidate beats violating candidate
        picked = ta.shortlist(rows, settings['constraints'])
        self.assertIn(1, picked)
        # Multiple hard constraints (GA & draw rate)
        rows_ga = ta.evaluate_constraints(rows, {'hard': {'max_goals_against': 0.5, 'max_draw_rate': 50.0}})
        self.assertFalse(rows_ga[0]['constraint_status']['passed'])
        self.assertTrue(any('场均失球' in v for v in rows_ga[0]['constraint_status']['violations']))


class TestEnhancedAnalytics(unittest.TestCase):
    def test_time_bands_and_generic_players(self):
        job = {
            'id': 'test_job',
            'runs': [
                {
                    'variant': 'A_0_H', 'seed': 101,
                    'result': {'score': [2, 1]},
                    'statistics': {'teams': [
                        {'xg': 1.8, 'shots': 15, 'shots_on_target': 7, 'passes': 400, 'completed_passes': 350, 'possession': 0.55},
                        {'xg': 0.9, 'shots': 8, 'shots_on_target': 3, 'passes': 320, 'completed_passes': 270, 'possession': 0.45},
                    ]},
                    'events': {
                        'collected': True,
                        'goals': [
                            {'side': 0, 'clock': None, 'nominal_minute': 11, 'scorer': {'side': 0, 'name': 'Player Alpha', 'ip_position': 'ST'}, 'assist': {'side': 0, 'name': 'Player Beta', 'ip_position': 'AMC'}, 'own_goal': False, 'cancelled': False},
                            {'side': 0, 'clock': 20500, 'scorer': {'side': 0, 'name': 'Player Alpha', 'ip_position': 'ST'}, 'assist': None, 'own_goal': False, 'cancelled': False},
                            {'side': 1, 'clock': 21000, 'scorer': {'side': 1, 'name': 'Opp Striker', 'ip_position': 'ST'}, 'assist': None, 'own_goal': False, 'cancelled': False},
                        ],
                        'cards': [
                            {'card': 'yellow', 'player': {'side': 0, 'name': 'Player Gamma', 'ip_position': 'DML'}},
                        ],
                        'live_condition': {
                            'finished': True,
                            'players': [
                                {'side': 0, 'name': 'Player Alpha', 'percent': [99.5, 81.2]},
                                {'side': 0, 'name': 'Player Beta', 'percent': [99.0, 77.8]},
                            ],
                        },
                    },
                },
            ],
        }
        out = ea.analyze_job(job, None)
        ov = out['variants']['A']['overall']
        self.assertEqual(ov['n'], 1)
        self.assertEqual(ov['yellow_per_match'], 1.0)
        bands = {b['band']: b for b in ov['time_bands']}
        self.assertEqual(bands['0-15']['gf'], 1)
        self.assertEqual(bands['75-90+']['gf'], 1)
        self.assertEqual(bands['75-90+']['ga'], 1)
        players = {p['name']: p for p in out['variants']['A']['players']}
        self.assertEqual(players['Player Alpha']['goals'], 2)
        self.assertEqual(players['Player Alpha']['avg_end_condition'], 81.2)
        self.assertEqual(players['Player Beta']['assists'], 1)
        self.assertEqual(players['Player Beta']['avg_end_condition'], 77.8)
        self.assertEqual(players['Player Gamma']['yellow'], 1)

    def test_clock_to_minute_early_goal_not_misclassified(self):
        # 1 minute = 240 native clock ticks (4 ticks/sec): 45s (clock=180) must be minute 0, NOT minute 180!
        self.assertEqual(ea._clock_to_minute(0), 0)
        self.assertEqual(ea._clock_to_minute(180), 0)
        self.assertEqual(ea._band_for_minute(ea._clock_to_minute(180)), '0-15')
        self.assertEqual(ea._clock_to_minute(9106), 37)
        self.assertEqual(ea._band_for_minute(ea._clock_to_minute(9106)), '30-45+')
        self.assertEqual(ea._clock_to_minute(22640), 94)
        self.assertEqual(ea._clock_to_minute(None, None, 12), 12)

    def test_multi_seed_sd_and_significance(self):
        runs = []
        for s in range(1, 6):
            runs.append({'variant': 'A', 'seed': s, 'result': {'score': [0, 1]}, 'statistics': {'teams': [{'xg': 0.7, 'shots': 8, 'shots_on_target': 2, 'passes': 300, 'completed_passes': 240, 'possession': 0.45}, {'xg': 1.5, 'shots': 14, 'shots_on_target': 6, 'passes': 380, 'completed_passes': 320, 'possession': 0.55}]}})
            runs.append({'variant': 'B', 'seed': s, 'result': {'score': [2, 0] if s != 3 else [1, 1]}, 'statistics': {'teams': [{'xg': 2.0, 'shots': 16, 'shots_on_target': 8, 'passes': 420, 'completed_passes': 370, 'possession': 0.58}, {'xg': 0.6, 'shots': 7, 'shots_on_target': 2, 'passes': 290, 'completed_passes': 230, 'possession': 0.42}]}})
        out = ea.analyze_job({'id': 'sig_test', 'runs': runs}, None)
        self.assertIsNotNone(out['variants']['B']['overall']['points_38_sd'])
        self.assertEqual(out['significance']['level'], 'significant')
        self.assertGreater(out['significance']['diff_points_38'], 50.0)


class TestSeasonSuite(unittest.TestCase):
    def test_five_league_rules(self):
        # Serie A stepped rule: 5, 10, 15, 19, 23
        sa = ss.resolve_discipline_rule('serie_a')
        self.assertEqual(sa['straight_red_games'], 1)
        self.assertEqual(ss.accumulate_yellow_ban(4, 1, 10, sa['thresholds']), (5, 1))
        self.assertEqual(ss.accumulate_yellow_ban(18, 1, 30, sa['thresholds']), (19, 1))
        # Premier League cutoff rule: 5th yellow at round 25 does NOT trigger a ban
        pl = ss.resolve_discipline_rule('premier_league')
        self.assertEqual(ss.accumulate_yellow_ban(4, 1, 25, pl['thresholds']), (5, 0))
        self.assertEqual(ss.accumulate_yellow_ban(9, 1, 28, pl['thresholds']), (10, 2))
        # Auto league DB ID resolution across all five major leagues
        self.assertEqual(ss.resolve_discipline_rule('auto', league_db_id=11)['id'], 'premier_league')
        self.assertEqual(ss.resolve_discipline_rule('auto', league_db_id=67)['id'], 'la_liga')
        self.assertEqual(ss.resolve_discipline_rule('auto', league_db_id=32)['id'], 'serie_a')
        self.assertEqual(ss.resolve_discipline_rule('auto', league_db_id=22)['id'], 'bundesliga')
        self.assertEqual(ss.resolve_discipline_rule('auto', league_db_id=16)['id'], 'ligue_1')
        # Custom rule
        cu = ss.resolve_discipline_rule('custom', custom_every_n=4, custom_red=2)
        self.assertEqual(cu['straight_red_games'], 2)
        self.assertEqual(ss.accumulate_yellow_ban(3, 1, 12, cu['thresholds']), (4, 1))

    def test_dual_tactic_switching(self):
        self.assertEqual(ss.select_tactic_for_match({'mode': 'off'}, is_home=False, opponent_rank=1, opponent_strength=80, own_strength=70), 'A')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'away_only'}, is_home=False, opponent_rank=18, opponent_strength=60, own_strength=70), 'B')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'away_only'}, is_home=True, opponent_rank=1, opponent_strength=80, own_strength=70), 'A')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'top_n', 'top_n': 6}, is_home=True, opponent_rank=5, opponent_strength=75, own_strength=70), 'B')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'away_top_n', 'top_n': 6}, is_home=True, opponent_rank=2, opponent_strength=80, own_strength=70), 'A')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'away_top_n', 'top_n': 6}, is_home=False, opponent_rank=2, opponent_strength=80, own_strength=70), 'B')
        self.assertEqual(ss.select_tactic_for_match({'mode': 'strength_delta', 'strength_delta': 2.0}, is_home=True, opponent_rank=4, opponent_strength=73.0, own_strength=70.5), 'B')

    def test_season_manager_latest_and_cancel(self):
        mgr = ss.ContinuousSeasonManager()
        self.assertIsNone(mgr.latest())
        self.assertFalse(mgr.is_busy())
        self.assertFalse(mgr.cancel('missing')['accepted'])
        mgr.jobs['s1'] = {'id': 's1', 'status': 'running', 'stage': 'running'}
        mgr._active_id = 's1'
        self.assertTrue(mgr.is_busy())
        self.assertEqual(mgr.latest()['id'], 's1')
        res = mgr.cancel('s1')
        self.assertTrue(res['accepted'])
        self.assertIn('取消', mgr.status('s1')['stage'])
        mgr.jobs['s1']['status'] = 'cancelled'
        self.assertFalse(mgr.is_busy())


class TestReliabilityAndPerformanceFixes(unittest.TestCase):
    def test_native_activation_error_exit_code_82(self):
        import desktop_engine
        steam_rows = [
            {'event': 'native_debug_text', 'text': 'SteamAPI_Init failed: did not locate a running instance of Steam'},
            {'event': 'activation_still_pending', 'word': 1},
        ]
        msg = desktop_engine.native_activation_error(82, steam_rows)
        self.assertIsNotNone(msg)
        self.assertIn('Steam', msg)
        timeout_rows = [{'event': 'activation_still_pending', 'word': 1}]
        msg2 = desktop_engine.native_activation_error(82, timeout_rows)
        self.assertIsNotNone(msg2)
        self.assertIn('激活超时', msg2)
        self.assertIsNone(desktop_engine.native_activation_error(0, steam_rows))
        self.assertIsNone(desktop_engine.native_activation_error(1, []))

    def test_begin_opponents_clears_cached_error_for_retry(self):
        import json, os, tempfile, threading
        import desktop_save_mode as dsm

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = root / 'abc123'
            folder.mkdir()
            (folder / 'dataset.json').write_text(json.dumps({'save_mode': 'career'}), encoding='utf8')
            prog = folder / 'opponent_progress_99.json'

            class DummyPool:
                def __init__(self):
                    self.submitted = 0
                def submit(self, fn):
                    self.submitted += 1

            lib = object.__new__(dsm.SaveLibrary)
            lib.root = root
            lib.lock = threading.Lock()
            lib.active = None
            lib.pool = DummyPool()
            lib.folder = lambda key: folder
            lib.check_binding = lambda f: None
            lib.index_data = lambda f: {'save_mode': 'career'}
            lib.opponent_report = lambda p: None

            # 1. Error from current PID is delivered once and unlinked so next click retries
            prog.write_text(json.dumps({
                'status': 'error',
                'profile': lib.OPPONENT_PROFILE,
                'stage': 'transient steam error',
                'pid': os.getpid(),
            }), encoding='utf8')
            first = lib.begin_opponents('abc123', 99)
            self.assertEqual(first['status'], 'error')
            self.assertFalse(prog.exists())
            second = lib.begin_opponents('abc123', 99)
            self.assertEqual(second['status'], 'reading')
            self.assertEqual(lib.pool.submitted, 1)

            # 2. Stale error from an earlier process (missing/old PID) is ignored and retried immediately
            lib.active = None
            prog.write_text(json.dumps({
                'status': 'error',
                'profile': lib.OPPONENT_PROFILE,
                'stage': 'old crash from prior session',
            }), encoding='utf8')
            third = lib.begin_opponents('abc123', 99)
            self.assertEqual(third['status'], 'reading')
            self.assertEqual(lib.pool.submitted, 2)

    def test_cleanup_stale_progress_sweeps_errors_and_preserves_valid_cache(self):
        import json, tempfile
        import desktop_save_mode as dsm

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = root / 'save01'
            folder.mkdir()
            (folder / 'dataset.json').write_text('{}', encoding='utf8')
            (folder / 'opponents_1.json').write_text('{"opponents":[]}', encoding='utf8')
            (folder / 'opponent_progress_1.json').write_text(json.dumps({'status': 'complete'}), encoding='utf8')
            (folder / 'opponent_progress_2.json').write_text(json.dumps({'status': 'error', 'stage': 'fail'}), encoding='utf8')
            (folder / 'league_progress_ita.json').write_text(json.dumps({'status': 'reading'}), encoding='utf8')
            (folder / 'real_progress_ita.json').write_text(json.dumps({'status': 'error'}), encoding='utf8')
            (folder / 'partial.tmp').write_text('tmp', encoding='utf8')

            lib = object.__new__(dsm.SaveLibrary)
            lib.root = root
            removed = lib.cleanup_stale_progress()
            self.assertEqual(removed, 4)
            self.assertTrue((folder / 'dataset.json').exists())
            self.assertTrue((folder / 'opponents_1.json').exists())
            self.assertTrue((folder / 'opponent_progress_1.json').exists())
            self.assertFalse((folder / 'opponent_progress_2.json').exists())
            self.assertFalse((folder / 'league_progress_ita.json').exists())
            self.assertFalse((folder / 'real_progress_ita.json').exists())
            self.assertFalse((folder / 'partial.tmp').exists())

    def test_load_board_preserves_imported_tactic_name(self):
        import tempfile
        from types import SimpleNamespace
        import desktop_league_testing as dlt

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / 'rosters').mkdir()
            (folder / 'rosters' / '77.json').write_text('[]', encoding='utf8')
            fake_app = SimpleNamespace(
                integer=lambda v, lo, hi, lbl: int(v),
                validate_scenario=lambda s: s,
            )

            class DummyLib:
                app = fake_app
                def folder(self, key): return folder
                def index_data(self, f):
                    return {'date': '2027-01-01', 'clubs': [{'uid': 77, 'name': 'Test Club'}], 'managed': [{'club_uid': 77}], 'leagues': [], 'competitions': {}, 'first_team_counts': {'77': 23}}
                def board_roster(self, key, club, side, scenario):
                    return scenario['teams'][side]

            lib = DummyLib()
            # 1. Custom imported .fmf tactic name is preserved
            scen_custom = {'teams': [{'tactic_name': 'Custom Counter 4231', 'roster_size': 23, 'players': []}, {}]}
            res_custom = dlt.load_board(lib, 'save1', 77, scen_custom, side=0)
            self.assertEqual(res_custom['scenario']['teams'][0]['tactic_name'], 'Custom Counter 4231')
            self.assertEqual(res_custom['source']['tactic_name'], 'Custom Counter 4231')

            # 2. Blank or default placeholder gets the standard board label
            scen_default = {'teams': [{'tactic_name': '默认／手动设置', 'roster_size': 23, 'players': []}, {}]}
            res_default = dlt.load_board(lib, 'save1', 77, scen_default, side=0)
            self.assertEqual(res_default['scenario']['teams'][0]['tactic_name'], '当前战术板 · 存档真实阵容')

    def test_analytics_by_league_and_sub_appearances(self):
        runs = [
            {
                'variant': 'B_0_H', 'seed': 101, 'result': {'score': [2, 1]},
                'statistics': {'teams': [
                    {'xg': 1.5, 'shots': 12, 'shots_on_target': 6, 'passes': 400, 'completed_passes': 330, 'possession': 0.52},
                    {'xg': 0.9, 'shots': 8, 'shots_on_target': 3, 'passes': 350, 'completed_passes': 280, 'possession': 0.48},
                ]},
                'events': {
                    'collected': True,
                    'goals': [{'side': 0, 'clock': 18000, 'scorer': {'side': 0, 'name': 'Sub Hero', 'ip_position': 'ST'}, 'own_goal': False}],
                    'substitutions': [{'side': 0, 'clock': 15600, 'player_on': {'name': 'Sub Hero', 'ip_position': 'ST'}}],
                    'cards': [],
                },
            },
            {
                'variant': 'B_1_A', 'seed': 101, 'result': {'score': [1, 1]},
                'statistics': {'teams': [
                    {'xg': 1.1, 'shots': 10, 'shots_on_target': 4, 'passes': 380, 'completed_passes': 310, 'possession': 0.51},
                    {'xg': 1.0, 'shots': 9, 'shots_on_target': 4, 'passes': 360, 'completed_passes': 290, 'possession': 0.49},
                ]},
                'events': {'collected': True, 'goals': [], 'cards': []},
            },
        ]
        schedule = {
            'B_0_H': {'group': 'B', 'opponent': 'Club A', 'league_name': 'League Alpha', 'tested_side': 0, 'venue': 'H'},
            'B_1_A': {'group': 'B', 'opponent': 'Club B', 'league_name': 'League Beta', 'tested_side': 1, 'venue': 'A'},
        }
        an = ea.analyze_job({'id': 'job-lg', 'runs': runs, 'schedule': schedule}, None)
        b_var = an['variants']['B']
        self.assertIn('League Alpha', b_var['by_league'])
        self.assertIn('League Beta', b_var['by_league'])
        self.assertEqual(b_var['by_league']['League Alpha']['wins'], 1)
        self.assertEqual(b_var['by_league']['League Beta']['draws'], 1)
        self.assertEqual(b_var['overall']['seed_avg_matches'], 2.0)
        sub_rec = next(p for p in b_var['players'] if p['name'] == 'Sub Hero')
        self.assertEqual(sub_rec['appearances'], 1)
        self.assertEqual(sub_rec['goals'], 1)

    def test_result_labels_batches_multiple_clubs(self):
        import tempfile
        from unittest import mock
        import desktop_player_display as dpd

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'provenance.json').write_text(json.dumps({'save_source': {'id': 'sv1'}}), encoding='utf8')
            for idx, cid in enumerate((101, 102, 103)):
                scen = {'teams': [
                    {'roster_source': {'id': 'sv1', 'club_uid': 100}, 'roster_size': 1, 'players': [{'name': 'HomeP', 'source_uid': 1, 'native_id': 11}]},
                    {'roster_source': {'id': 'sv1', 'club_uid': cid}, 'roster_size': 1, 'players': [{'name': f'OppP{idx}', 'source_uid': 10 + idx, 'native_id': 20 + idx}]},
                ]}
                (d / f'B_{idx}_H.json').write_text(json.dumps(scen), encoding='utf8')

            batch_calls = []
            def fake_batch(lib, key, clubs):
                batch_calls.append((key, list(clubs)))
                return {
                    100: {'1': {'raw': 'HomeP', 'zh': '主队球员'}},
                    101: {'10': {'raw': 'OppP0', 'zh': '客队0'}},
                    102: {'11': {'raw': 'OppP1', 'zh': '客队1'}},
                    103: {'12': {'raw': 'OppP2', 'zh': '客队2'}},
                }

            with mock.patch.object(dpd, 'read_labels_batch', side_effect=fake_batch), \
                 mock.patch.object(dpd, 'current_rows', side_effect=AssertionError('should batch instead of per-club calls')):
                out = dpd.result_labels(object(), d, ['B_0_H', 'B_1_H', 'B_2_H'])
            self.assertEqual(len(batch_calls), 1)
            self.assertEqual(set(batch_calls[0][1]), {100, 101, 102, 103})
            self.assertEqual(out['B_2_H'][1]['22'], ['OppP2', '客队2'])

    def test_warm_batch_read_rows_recovers_interleaved_exception(self):
        import tempfile
        import desktop_warm_batch as dwb

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'interleaved.jsonl'
            p.write_text(
                '{"event":"a","v":1}\n'
                '{"event":"native_phase_configuration","players":[{"slot":0}{"event":"exception","code":"0x80000004"}\n'
                ',{"slot":1}]}\n'
                '{"event":"b","v":2}\n',
                encoding='utf8',
            )
            rows = dwb.read_rows(p)
            self.assertEqual([r['event'] for r in rows], ['a', 'exception', 'native_phase_configuration', 'b'])
            self.assertEqual(len(rows[2]['players']), 2)


if __name__ == '__main__':
    unittest.main()
