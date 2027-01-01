import copy
import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import fm27_tactic_pool as pools


def cell(position='GK',role='Goalkeeper',duty='0'):
    return {'position':position,'role':role,'duty':duty,'instructions':{'1':0},'target_player':255,'target_position':0}


TACTIC_POSITIONS=['GK','DR','DCR','DCL','DL','DMC','MCR','MCL','AMR','AML','ST']


def tactic(name='测试战术',mentality=3,extra='0',plan=True):
    value={'tactic_name':name,'mentality':mentality,'instructions':{'1':2,'2':1},
        'native_extra_team_bits':extra,
        'phases':[[cell(position)for position in TACTIC_POSITIONS]for _ in range(2)]}
    if plan:value['native_source_plan']={'value':{'phases':[],'instructions':{}},'signature':'a'*64}
    return value


def team(name='球队'):
    return {'name':name,'tactic_name':'原战术','mentality':5,'instructions':{'1':1},
        'native_extra_team_bits':'4','phases':[[cell()for _ in range(11)],[cell()for _ in range(11)]],
        'lineup':list(range(11)),
        'players':[{'name':f'球员{index}','native_id':index,'attributes':[10]*69}for index in range(16)],
        'squad':[{'source_uid':index,'attributes':[7]*69}for index in range(2)],
        'native_source_plan':{'value':{'phases':[],'instructions':{}},'signature':'b'*64}}


def entry(name='战术一',weight=1,plan=True):
    return {'name':name,'weight':weight,'tactic':tactic(name,plan=plan)}


def pool(entries=None,enabled=True):
    entries=[entry()]if entries is None else entries
    return {'profile':pools.PROFILE,'enabled':enabled,'entries':entries}


def scenario(entries=None,enabled=True):
    return {'schema':3,'rules':'lab','fixture':'bundled_match_pkm',
        'teams':[team('主队'),team('客队')],
        'away_tactic_pool':pool(entries,enabled)}


class DefaultsTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(pools.defaults(),{'enabled':False,'entries':[]})
        self.assertEqual(pools.normalize(pools.defaults()),{'profile':pools.PROFILE,'enabled':False,'entries':[]})
        self.assertEqual((pools.MAX_ENTRIES,pools.MAX_NAME,pools.PROFILE),(128,80,'away-tactic-pool-v1'))

    def test_uniform_setting_of_earlier_versions_is_ignored(self):
        for uniform in ({'enabled':True,'attribute_value':15},{'enabled':False,'attribute_value':7},None,'x'):
            source=scenario();source['away_tactic_pool']['uniform']=uniform
            self.assertNotIn('uniform',pools.normalize(source['away_tactic_pool']))
            self.assertEqual(pools.expand(source,0)['teams'][1]['players'],source['teams'][1]['players'])


class NormalizeTests(unittest.TestCase):
    def test_rejects_invalid_top_level_values(self):
        for value in [None,[],{'enabled':True},{'profile':'other'},{'enabled':True,'entries':[]}]:
            with self.assertRaises(ValueError):
                pools.normalize(value)

    def test_rejects_too_many_entries(self):
        many=[entry(f'战术{index}')for index in range(pools.MAX_ENTRIES+1)]
        with self.assertRaisesRegex(ValueError,'最多允许'):
            pools.normalize({'entries':many})

    def test_accepts_entries_up_to_limit(self):
        many=[entry(f'战术{index}')for index in range(pools.MAX_ENTRIES)]
        self.assertEqual(len(pools.normalize({'entries':many})['entries']),pools.MAX_ENTRIES)

    def test_rejects_invalid_entry_fields(self):
        cases=[{'entries':'x'},{'entries':[{}]},{'entries':[{'name':'','weight':1,'tactic':tactic()}]},
            {'entries':[{'name':'a'*81,'weight':1,'tactic':tactic()}]},
            {'entries':[{'name':'a\nb','weight':1,'tactic':tactic()}]},
            {'entries':[{'name':'a','weight':0,'tactic':tactic()}]},
            {'entries':[{'name':'a','weight':1001,'tactic':tactic()}]},
            {'entries':[{'name':'a','weight':True,'tactic':tactic()}]},
            {'entries':[{'name':'a','weight':1.5,'tactic':tactic()}]},
            {'entries':[{'name':'a','weight':1,'tactic':tactic(),'extra':1}]},
            {'entries':[{'name':'a','weight':1,'tactic':None}]}]
        for value in cases:
            with self.assertRaises(ValueError):
                pools.normalize(value)

    def test_rejects_invalid_tactic_core(self):
        for mentality in [0,8,None,'3',True]:
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':{**tactic(),'mentality':mentality}}]})
        for instructions in [None,{'a':1},{'1':-1},{'1':1<<32},{'1':True},{'1':'2'}]:
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':{**tactic(),'instructions':instructions}}]})
        for extra in [None,1,'-1','12x','0'*40,str(1<<128)]:
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':{**tactic(),'native_extra_team_bits':extra}}]})

    def test_rejects_invalid_phases_and_cells(self):
        broken=[{**tactic(),'phases':[[]]},
            {**tactic(),'phases':[[cell()for _ in range(11)],[cell()for _ in range(10)]]},
            {**tactic(),'phases':[[cell()for _ in range(11)]+[None],[cell()for _ in range(11)]]}]
        for value in broken:
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':value}]})
        base=cell()
        for index,field in enumerate(['position','role','duty']):
            broken=dict(base);broken[field]=None
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':{**tactic(),'phases':[[broken]+[cell()for _ in range(10)],[cell()for _ in range(11)]]}}]})
        broken=dict(base);broken['target_player']=256
        with self.assertRaises(ValueError):
            pools.normalize({'entries':[{'name':'a','weight':1,'tactic':{**tactic(),'phases':[[broken]+[cell()for _ in range(10)],[cell()for _ in range(11)]]}}]})

    def test_rejects_invalid_source_plan(self):
        for plan in [{'value':{}},{'value':{},'signature':'x'},{'value':{},'signature':'a'*63},[],'x']:
            value={**tactic(),'native_source_plan':plan}
            with self.assertRaises(ValueError):
                pools.normalize({'entries':[{'name':'a','weight':1,'tactic':value}]})

    def test_canonicalizes_and_copies_input(self):
        source={'enabled':False,'entries':[{'name':'  战术一  ','weight':2,
            'tactic':{**tactic(extra='0004'),'instructions':{'01':0,'10':3}}}]}
        normalized=pools.normalize(source)
        self.assertEqual(normalized['entries'][0]['name'],'战术一')
        self.assertEqual(normalized['entries'][0]['tactic']['native_extra_team_bits'],'4')
        self.assertEqual(normalized['entries'][0]['tactic']['instructions'],{'1':0,'10':3})
        normalized['entries'][0]['tactic']['phases'][0][0]['position']='XX'
        self.assertEqual(source['entries'][0]['tactic']['phases'][0][0]['position'],'GK')


class ProbabilityTests(unittest.TestCase):
    def test_probabilities_follow_weights(self):
        entries=[entry('甲',1),entry('乙',3)]
        rows=pools.probabilities(entries)
        self.assertEqual([row['weight']for row in rows],[1,3])
        self.assertAlmostEqual(rows[0]['probability'],0.25)
        self.assertAlmostEqual(rows[1]['probability'],0.75)
        self.assertAlmostEqual(sum(row['probability']for row in rows),1.0)

    def test_single_entry_and_empty_pool(self):
        self.assertEqual(pools.probabilities([entry()]),[{'weight':1,'probability':1.0}])
        with self.assertRaises(ValueError):
            pools.probabilities([])

    def test_rejects_invalid_weight(self):
        with self.assertRaises(ValueError):
            pools.probabilities([{'weight':0}])


class AllocationTests(unittest.TestCase):
    CASES=[([1,1,1],100,[34,33,33]),([333,333,333],100,[34,33,33]),([34,33,33],1,[1,0,0]),([1,1,1,1],2,[1,1,0,0]),
        ([50,0,50],5,[3,0,2]),([1,999],10,[0,10]),([10,60,30],7,[1,4,2]),([7],9,[9])]

    def test_counts_follow_largest_remainder(self):
        for weights,total,want in self.CASES:
            self.assertEqual(pools.allocate(weights,total),want)

    def test_counts_always_sum_to_the_total(self):
        for total in (1,2,7,99,100,10000):
            for weights in ([1]*3,[1]*128,[5,0,3],[1000,1,1],[17,29,54]):
                counts=pools.allocate(weights,total)
                self.assertEqual(sum(counts),total)
                for weight,count in zip(weights,counts):
                    self.assertLess(abs(count-weight*total/sum(weights)),1)
        with self.assertRaises(ValueError):pools.allocate([0,0],5)

    def test_matches_are_spread_evenly(self):
        for weights,total in (([50,30,20],100),([1,1,1],100),([90,5,5],60),([1]*10,4)):
            value=pool([entry(str(n),weight)for n,weight in enumerate(weights)])
            seeds=[total*7-n for n in range(total)]
            chosen=list(pools.assign(value,seeds).values());counts=pools.allocate(weights,total)
            self.assertEqual([chosen.count(n)for n in range(len(weights))],counts)
            for length in range(1,total+1):
                for index,count in enumerate(counts):
                    self.assertLess(abs(chosen[:length].count(index)-count*length/total),1.5)

    def test_assignment_depends_only_on_the_seed_list(self):
        value=pool([entry('甲',1),entry('乙',2),entry('丙',3)])
        seeds=[42,0,1000,7,9,3]
        self.assertEqual(pools.assign(value,seeds),pools.assign(copy.deepcopy(value),list(seeds)))
        self.assertEqual(list(pools.assign(value,seeds)),seeds)


class CompletedDrawTests(unittest.TestCase):
    def test_same_seed_ab_pair_counts_as_one_draw(self):
        runs=[{'seed':42,'variant':variant,'tactic_pool_entry':{'index':1}}for variant in ('A','B')]
        runs.append({'seed':43,'variant':'B','tactic_pool_entry':{'index':0}})
        self.assertEqual(pools.completed_draw_counts(runs,2),{'0':1,'1':1})

    def test_conflicting_opponents_for_one_seed_are_rejected(self):
        runs=[{'seed':42,'tactic_pool_entry':{'index':index}}for index in (0,1)]
        with self.assertRaises(ValueError):pools.completed_draw_counts(runs,2)


class EntryTests(unittest.TestCase):
    def test_entry_from_imported_team(self):
        source=team('客队甲');source['tactic_name']='导入战术'
        value=pools.entry_from_team(source)
        self.assertEqual(value['name'],'导入战术')
        self.assertEqual(value['weight'],1)
        self.assertEqual(value['tactic']['tactic_name'],'导入战术')
        self.assertEqual(value['tactic']['mentality'],source['mentality'])
        self.assertEqual(value['tactic']['instructions'],source['instructions'])
        self.assertEqual(value['tactic']['native_extra_team_bits'],source['native_extra_team_bits'])
        self.assertEqual(value['tactic']['phases'],source['phases'])
        self.assertEqual(value['tactic']['native_source_plan'],source['native_source_plan'])
        value['tactic']['native_source_plan']['signature']='c'*64
        self.assertEqual(source['native_source_plan']['signature'],'b'*64)
        self.assertEqual(len(pools.normalize({'entries':[value]})['entries']),1)

    def test_entry_from_team_name_overrides_and_omits_source_plan(self):
        source=team('客队乙');source.pop('native_source_plan')
        value=pools.entry_from_team(source,'自定义名称')
        self.assertEqual(value['name'],'自定义名称')
        self.assertNotIn('native_source_plan',value['tactic'])

    def test_entry_from_team_rejects_invalid_name(self):
        with self.assertRaises(ValueError):
            pools.entry_from_team(team(),'')


class ApplyTests(unittest.TestCase):
    def test_apply_swaps_the_tactic_and_keeps_the_players(self):
        target=team('客队');before=copy.deepcopy(target)
        source=entry('统一战术')
        pools.apply(target,source)
        self.assertEqual(target['tactic_name'],'统一战术')
        self.assertEqual(target['mentality'],3)
        self.assertEqual(target['instructions'],{'1':2,'2':1})
        self.assertEqual(target['native_extra_team_bits'],'0')
        self.assertEqual(target['phases'],source['tactic']['phases'])
        self.assertEqual(target['native_source_plan'],source['tactic']['native_source_plan'])
        self.assertEqual(target['players'],before['players'])
        self.assertEqual(target['squad'],before['squad'])

    def test_apply_removes_stale_source_plan_when_entry_has_none(self):
        target=team('客队')
        self.assertIn('native_source_plan',target)
        pools.apply(target,entry('无来源',plan=False))
        self.assertNotIn('native_source_plan',target)



class ExpandTests(unittest.TestCase):
    def test_execution_policy_and_real_player_ca_survive_each_draw(self):
        source=scenario([entry('甲'),entry('乙')])
        source['experimental_execution']=[{'understanding':20,'buy_in':35,'opposition':80},
                                          {'understanding':85,'buy_in':65,'opposition':30}]
        for i,p in enumerate(source['teams'][1]['players']):
            p['native_profile']={'current_ability':90+i}
        before=copy.deepcopy(source)
        for index in range(2):
            expanded=pools.expand(source,index)
            self.assertEqual(expanded['experimental_execution'],source['experimental_execution'])
            self.assertEqual([p['native_profile']['current_ability']for p in expanded['teams'][1]['players']],
                             list(range(90,106)))
            expanded['experimental_execution'][1]['understanding']=0
        self.assertEqual(source,before)

    def test_expand_copies_scenario_and_removes_pool(self):
        source=scenario([entry('甲'),entry('乙')]);snapshot=copy.deepcopy(source)
        expanded=pools.expand(source,1)
        self.assertNotIn('away_tactic_pool',expanded)
        self.assertEqual(source,snapshot)
        self.assertEqual(expanded['teams'][1]['tactic_name'],'乙')
        self.assertEqual(expanded['teams'][1]['mentality'],3)
        self.assertEqual(expanded['teams'][0]['tactic_name'],'原战术')
        self.assertEqual(expanded['teams'][1]['players'],source['teams'][1]['players'])
        expanded['teams'][1]['phases'][0][0]['position']='XX'
        self.assertEqual(source['teams'][1]['phases'][0][0]['position'],'GK')

    def test_expand_side_and_invalid_requests(self):
        source=scenario([entry('甲'),entry('乙')])
        home=pools.expand(source,0,side=0)
        self.assertEqual(home['teams'][0]['tactic_name'],'甲')
        self.assertEqual(home['teams'][1]['tactic_name'],'原战术')
        for index in [2,-1,'0',None]:
            with self.assertRaises(ValueError):
                pools.expand(source,index)
        with self.assertRaises(ValueError):
            pools.expand({'schema':3,'teams':source['teams']},0)
        with self.assertRaises(ValueError):
            pools.expand(scenario([],enabled=False),0)

    def test_expand_follows_assignment(self):
        value=pool([entry('甲',1),entry('乙',3),entry('丙',2)])
        source=scenario(value['entries'])
        seeds=[11,12,13,14]
        chosen=pools.assign(value,seeds)
        for seed,index in chosen.items():
            expanded=pools.expand(source,index)
            self.assertEqual(expanded['teams'][1]['tactic_name'],value['entries'][index]['name'])
            self.assertEqual(expanded,pools.expand(source,index))


class SummaryTests(unittest.TestCase):
    def test_summary_exposes_public_fields_and_probabilities(self):
        value=pool([entry('甲',1),entry('乙',3)])
        result=pools.summary(value,'job-4')
        self.assertEqual(result['profile'],pools.PROFILE)
        self.assertEqual(result['salt'],'job-4')
        self.assertEqual([row['index']for row in result['entries']],[0,1])
        self.assertEqual([row['name']for row in result['entries']],['甲','乙'])
        self.assertAlmostEqual(sum(row['probability']for row in result['entries']),1.0)
        self.assertEqual(set(result['entries'][0]),{'index','name','weight','probability'})
        self.assertNotIn('native_extra_team_bits',json.dumps(result))

    def test_summary_without_salt_omits_it(self):
        self.assertNotIn('salt',pools.summary(pool()))


if __name__=='__main__':
    unittest.main()
