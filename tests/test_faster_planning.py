"""Work that is remembered must not change an answer, and must not be done again."""
import copy,itertools,random,threading,unittest
from unittest.mock import patch
import source_path
import desktop_best_search as search,desktop_best_tactic as best,desktop_tactical_analysis as analysis,desktop_warm_batch as warm

def old_vector(space,row):
    """The features as they were worked out before anything was remembered."""
    total={}
    for o in row:
        for name,value in space.parts[o]:total[name]=total.get(name,0.)+value
    if any(space.moves[o]for o in row):
        places=[list(phase)for phase in space.places]
        for o in row:
            if space.moves[o]:option=space.options[o];places[option['phase']][option['slot']]=option['position']
        for name,value in space._shape(places).items():
            if value!=space.shape_own[name]:total[space.index[name]]=float(value-space.shape_own[name])
        for change in space.changes(row):
            if len(change)==2:
                phase=space.options[change[0]]['phase'];first,second=sorted(space.options[o]['slot']for o in change)
                total[space.index[f'swap|{phase}|{first}|{second}']]=1.;total[space.index['count|']]-=1.
    return {name:value for name,value in total.items()if value}

def settings():
    own=['GK','DC','DCR','DCL','DL','DR','MC','MCR','AML','AMR','ST'];own=[p for p in own if p in search.PLACES];found=[]
    for phase in range(2):
        for slot in range(1,len(own)):
            for place in own[1:]:
                for role in 'xy':
                    if (place,role)!=(own[slot],'x'):found.append(dict(kind='cell',phase=phase,slot=slot,position=place,role=role,factor=len(own)*phase+slot))
    return dict(options=found,own=dict(cells=[[[p,'x']for p in own]]*2,mentality=4,team={},player=[[{}]*len(own)]*2),forbidden=[],contexts=[{}],design_key='k')

class Planning(unittest.TestCase):
    def test_features_are_the_same_in_value_and_order(self):
        space=search._Space(settings());r=random.Random(1);n=0
        for _ in range(3000):
            row=tuple(sorted(r.sample(range(len(space.options)),r.randint(1,4))))
            if len({space.factor[o]for o in row})<len(row):continue
            try:expected=old_vector(space,row)
            except KeyError:continue        # a swap this space has no name for
            for _ in range(2):self.assertEqual(list(space.vector(row).items()),list(expected.items()))
            n+=1
        self.assertGreater(n,1000)
    def test_a_shape_is_worked_out_once(self):
        space=search._Space(settings());row=next((o,)for o,m in enumerate(space.moves)if m)
        with patch.object(space,'_shape',wraps=space._shape)as shape:
            for _ in range(5):space.vector(row)
        self.assertEqual(shape.call_count,1)
    def test_forbidden_pairs(self):
        pairs=[[0,3],[2,1],[4,5]];rule=best._rules(dict(forbidden=pairs),None)
        for n in range(5):
            for row in itertools.combinations(range(6),n):self.assertEqual(rule(row),not any(set(p)<=set(row)for p in pairs))
    def test_a_copy_equals_deepcopy_and_is_its_own(self):
        value={'a':[1,{'b':None,'c':'x'}],'d':1.5};made=analysis.copied(value)
        self.assertEqual(repr(made),repr(copy.deepcopy(value)));made['a'][1]['c']='y';self.assertEqual(value['a'][1]['c'],'x')
    def test_a_solution_from_its_first_number_is_exact(self):
        def old(lower,right):
            out=[]
            for i,(row,value)in enumerate(zip(lower,right)):out.append((value-search.sumprod(out,row[:i]))/row[i])
            return out
        r=random.Random(2);lower=[[r.gauss(0,1)for _ in range(i)]+[1+r.random()]for i in range(60)]
        for first in (0,1,30,59,60):
            right=[0.]*first+[r.gauss(0,1)if r.random()<.5 or i==first else 0. for i in range(first,60)]
            self.assertEqual(search._forward(lower,right),old(lower,right))
    def test_leaving_out_changes_decides_as_a_full_calculation_does(self):
        s=settings();r=random.Random(3);space=search._Space(s);rows=[]
        while len(rows)<300:
            row=tuple(sorted(r.sample(range(len(space.options)),r.randint(0,5))))
            if len({space.factor[o]for o in row})==len(row)and not space.crowded(row):rows.append((row,0,r.gauss(.1*len(row),1)))
        model=search.learn(s,rows,[300],lambda row:True);checked=0
        def old(row):
            def score(rows):return [g-model.space.caution*e-model.space.price*len(model.space.changes(q))for q,(g,e)in zip(rows,model._gain(rows))]
            best=score([row])[0]if row else 0.
            while row:
                outs=[(o,)for o in row]+model.space.without(row);fewer=[tuple(o for o in row if o not in out)for out in outs]
                values=score(fewer);top=max(range(len(fewer)),key=lambda i:(values[i],-i))
                self.assertLess(max(abs(a-b)for a,b in zip(values,model._rough(row,fewer))),1e-7)   # a tenth of the margin in _cautious
                if values[top]<best:break
                row,best=fewer[top],values[top]
            return row if best>0 else()
        for row,_,_ in rows[:60]:self.assertEqual(model._cautious(row),old(row));checked+=len(row)
        self.assertGreater(checked,50)

if __name__=='__main__':unittest.main()
