"""The tactics of a round are made while its first matches are being played."""
import sys,unittest
import source_path
import test_fed_engines as fed

class LaterInputs(fed.FedEngines):
    def test_inputs_are_made_as_the_engines_need_them(self):
        runner=self.runner(match={str(s):.2 for s in range(20)});results=[];made=[]
        def prepare(task):made.append((task['seed'],len(results)));task['scenario']={}
        tasks=self.tasks(range(20))
        for task in tasks:del task['scenario'];task['prepare']=prepare
        with runner.hold_engines():runner.run(tasks,results.append)
        self.assertEqual(sorted(s for s,_ in made),list(range(20)));self.assertEqual(len(results),20)
        self.assertGreater(max(n for _,n in made),5);self.assertTrue(all('prepare'not in t for t in tasks));self.gone()
    def test_an_input_that_cannot_be_made_fails_the_run(self):
        runner=self.runner();tasks=self.tasks(range(4))
        def prepare(task):raise ValueError('changed input')
        tasks[2]['prepare']=prepare
        with self.assertRaisesRegex(ValueError,'changed input'),runner.hold_engines():runner.run(tasks,lambda run:None)
        self.gone()
for name in [n for n in dir(fed.FedEngines)if n.startswith('test_')]:setattr(LaterInputs,name,None)
