"""Engines that take one match after another, and stay between the rounds of a search."""
import ctypes,json,os,subprocess,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
import source_path
import desktop_warm_batch as warm
FAKE=str(Path(__file__).with_name('fake_engine.py'));POPEN=subprocess.Popen
ABLE=dict(protocol=2,max_jobs=1000000,execution_context_reset=True,per_match_resource_release=True,event_telemetry_version=1)

def alive(pid):
    handle=ctypes.windll.kernel32.OpenProcess(0x1000,False,pid)
    if not handle:return False
    code=ctypes.c_ulong();ctypes.windll.kernel32.GetExitCodeProcess(handle,ctypes.byref(code));ctypes.windll.kernel32.CloseHandle(handle)
    return code.value==259

class FedEngines(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.runs=self.root/'run';self.runs.mkdir();self.home=self.root/'home';self.home.mkdir()
        (self.root/'fm27_native').mkdir();(self.root/'fm27_native/FM27Simulator.exe').write_bytes(b'fake')
        for context in (patch.object(warm.subprocess,'Popen',self.popen),patch.object(warm,'own_child_processes'),patch.object(warm,'require_space'),
                        patch.dict(os.environ,FAKE_ENGINE_HOME=str(self.home))):
            context.start();self.addCleanup(context.stop)
    def popen(self,command,**options):return POPEN([sys.executable,'-S',FAKE,*command[1:]],**{**options,'cwd':str(self.root)})
    def runner(self,workers=2,able=ABLE,**rules):
        (self.home/'rules.json').write_text(json.dumps(rules));warm.DesktopWarmRunner._capabilities_cache.clear()
        with patch.object(warm.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(able).encode(),b'')):
            runner=warm.DesktopWarmRunner(self.root,workers)
        runner.start_backoff=.01;runner.postprocess=lambda task,rows,receipt,path,ack,*_:dict(seed=task['seed'],worker=ack['pid'],index=ack['index'],variant='B')
        return runner
    def tasks(self,seeds):
        return [dict(path=self.runs/f'{s}.jsonl',config=self.root/'c.bin',seed=s,scenario={},variant='B',event_details=False,key=str(s))for s in seeds]
    def engines(self):return [tuple(map(int,p.name.split('_')[1:]))for p in self.home.glob('started_*')]
    def gone(self,within=0):
        # The stand-in's second process outlives a killed first one until its sleep ends; the real host's does not.
        end=time.time()+within
        while time.time()<end and any(alive(p)for pair in self.engines()for p in pair):time.sleep(.1)
        self.assertEqual([p for pair in self.engines()for p in pair if alive(p)],[])
        self.assertEqual([t.name for t in threading.enumerate()if t.name.startswith('fm27-desktop')],[])

    def test_rounds_share_their_engines_and_none_is_left(self):
        runner=self.runner();results=[]
        with runner.hold_engines():
            for seeds in (range(6),range(6,12),range(12,14)):runner.run(self.tasks(seeds),results.append)
            self.assertEqual(len([p for pair in self.engines()for p in pair if alive(p)]),4)
        self.assertEqual(sorted(r['seed']for r in results),list(range(14)))
        self.assertEqual(len(self.engines()),2);self.gone()

    def test_without_holding_a_run_closes_its_engines(self):
        runner=self.runner();results=[]
        for seeds in (range(3),range(3,6)):runner.run(self.tasks(seeds),results.append);self.gone()
        self.assertEqual((len(results),len(self.engines())),(6,4))

    def test_a_free_engine_takes_matches_that_wait_behind_a_long_one(self):
        runner=self.runner(match={'0':3});results=[]
        with runner.hold_engines():
            runner.run(self.tasks(range(12)),results.append)
        slow=next(r['worker']for r in results if r['seed']==0)
        # At most the two handed over ahead wait for the long match; dealt in advance it would be five.
        self.assertLessEqual(sum(r['worker']==slow for r in results),3);self.assertEqual(len(results),12)

    def test_engines_play_on_while_the_feeder_pauses(self):
        runner=self.runner(match={str(s):.05 for s in range(40)});results=[];real=warm.EngineSessions.feed
        resume=threading.Event();paused=set();finished=[]
        def feed(engines,pipe,*rest):
            if pipe in paused:resume.wait()
            given=real(engines,pipe,*rest)
            if given:paused.add(pipe)
            return given
        def look():
            count=lambda:len(list(self.runs.glob('*.worker_done')));end=time.time()+90
            while count()<14 and time.time()<end:time.sleep(.05)
            time.sleep(1);finished.append(count());resume.set()  # one more would show by now
        with patch.object(warm.EngineSessions,'feed',feed),runner.hold_engines():
            timer=threading.Thread(target=look);timer.start();runner.run(self.tasks(range(40)),results.append);timer.join()
        # Each of the two engines was given the one it plays and six behind it.
        self.assertEqual(finished,[14]);self.assertEqual(sorted(r['seed']for r in results),list(range(40)));self.gone()

    def test_the_last_matches_are_not_held_ahead(self):
        runner=self.runner(workers=2);engines=warm.EngineSessions(runner,False,False,100);most=[]
        class Pipe:
            connected=True
            def send(self,lines):pass
        for waiting in (1,2,6,10,14,18,40):
            engines.waiting.clear();engines.waiting.extend(self.tasks(range(100*waiting,101*waiting)));chunk=[]
            engines.feed(Pipe(),None,self.root/'m.txt',chunk,0);most.append(len(chunk))
        self.assertEqual(most,[1,1,2,3,4,5,7])

    def test_matches_held_but_not_played_are_left_for_a_resumed_run(self):
        runner=self.runner(match={str(s):.3 for s in range(40)});first=[];tasks=lambda:self.tasks(range(40))
        def result(run):
            first.append(run)
            if len(first)==2:runner.cancel()
        with runner.hold_engines():runner.run(tasks(),result)
        self.gone();played={r['seed']for r in first}
        held=sum((len(m.read_text(encoding='utf8').splitlines())-2)//5 for m in self.runs.glob('worker_sessions/*/manifest.txt'))
        self.assertGreaterEqual(held,len(played)+4)
        again=self.runner();rest=[]
        with patch.dict(os.environ,FM27_EXPECTED_DLL_SHA256='test'):again.run([t for t in tasks()if t['seed']not in played],rest.append)
        self.assertEqual(sorted([*played,*(r['seed']for r in rest)]),list(range(40)));self.assertEqual(len(first),len(played));self.gone()

    def test_cancel_while_playing_and_between_rounds(self):
        for between in (False,True):
            with self.subTest(between=between):
                runner=self.runner(match={str(s):.3 for s in range(100)});results=[]
                with runner.hold_engines():
                    if between:
                        runner.run(self.tasks(range(4)),results.append);runner.cancel();time.sleep(1.5);self.gone()
                    else:
                        threading.Timer(1.2,runner.cancel).start();runner.run(self.tasks(range(10,60)),results.append);self.gone()
                self.assertLess(len(results),50)

    def test_an_engine_that_dies_fails_the_run_and_closes_the_others(self):
        runner=self.runner(crash=['5']);results=[]
        with self.assertRaises(RuntimeError),runner.hold_engines():runner.run(self.tasks(range(12)),results.append)
        self.assertEqual([r['seed']for r in results if r.get('failed')],[5]);self.gone()

    def test_an_error_between_rounds_leaves_no_engine(self):
        runner=self.runner()
        with self.assertRaises(ZeroDivisionError),runner.hold_engines():
            runner.run(self.tasks(range(4)),lambda run:None);1/0
        self.gone()

    def test_an_error_in_the_callback_leaves_no_engine(self):
        runner=self.runner()
        with self.assertRaises(ZeroDivisionError),runner.hold_engines():runner.run(self.tasks(range(8)),lambda run:1/0)
        self.gone()

    def test_an_engine_killed_between_rounds_is_replaced(self):
        runner=self.runner(match={str(s):3 for s in range(4,10)});results=[]  # long enough for the new engine to start on a busy computer
        with runner.hold_engines():
            runner.run(self.tasks(range(4)),results.append)
            [os.kill(pid,9)for pid in self.engines()[0]];time.sleep(1)
            runner.run(self.tasks(range(4,10)),results.append)
        self.assertEqual(sorted(r['seed']for r in results),list(range(10)));self.assertEqual(len(self.engines()),3);self.gone()

    def test_a_damaged_match_is_played_again(self):
        runner=self.runner();results=[];(self.home/'damage_0').write_text('');(self.home/'damage_5').write_text('')
        with runner.hold_engines():runner.run(self.tasks(range(6)),results.append)
        self.assertEqual(sorted(r['seed']for r in results),list(range(6)));self.assertEqual(runner.replays,{'0.jsonl':1,'5.jsonl':1})
        self.assertTrue((self.runs/'0.resume1.jsonl').exists());self.gone()

    def test_slow_starts_are_repeated_and_a_refusing_engine_fails(self):
        (self.home/'slow_starts').write_text('2');runner=self.runner(workers=1);results=[]
        runner.run(self.tasks(range(3)),results.append)
        self.assertEqual((len(results),runner.start_retries),(3,2));self.gone()
        runner=self.runner(refuse=True);results=[]
        with self.assertRaises(RuntimeError):runner.run(self.tasks(range(10,13)),results.append)
        self.assertTrue(results[0]['failed']);self.gone()

    def test_an_engine_that_closes_too_slowly_after_a_stop_is_no_failed_match(self):
        for fed in (True,False):
            runner=self.runner(hang=['1','11'],hang_for=8,able=ABLE if fed else {**ABLE,'event_telemetry_version':0});runner.cleanup_timeout=1;results=[]
            self.assertEqual(runner.feeds,fed)
            def result(run):
                results.append(run);end=time.time()+60
                while time.time()<end and not(self.home/('hanging_1'if fed else'hanging_11')).exists():time.sleep(.05)
                runner.cancel()
            runner.run(self.tasks((0,1) if fed else (10,11)),result)  # raises nothing: the run was stopped on purpose
            self.assertEqual([r['seed']for r in results if not r.get('failed')],[0 if fed else 10]);self.assertEqual(len(results),1)
            self.assertTrue(any(record.get('forced_stop')for record in runner.session_diagnostics));self.gone(30)

    def test_an_engine_that_has_played_all_and_closes_too_slowly_is_no_failed_match(self):
        for stopped in (True,False):
            runner=self.runner(linger=4);runner.cleanup_timeout=1;results=[]
            def result(run):
                results.append(run)
                if stopped and len(results)==4:runner.cancel()
            with runner.hold_engines():runner.run(self.tasks(range(4) if stopped else range(10,14)),result)
            self.assertEqual([len(results),[r for r in results if r.get('failed')]],[4,[]])
            self.assertTrue(any(record.get('forced_stop')for record in runner.session_diagnostics));self.gone(30)

    def test_an_engine_without_progress_is_stopped(self):
        runner=self.runner(hang=['1']);runner.timeout=2;runner.cleanup_timeout=1;results=[]
        with self.assertRaises(RuntimeError):runner.run(self.tasks(range(4)),results.append)
        self.gone()

    def test_no_more_engines_start_at_once_than_allowed(self):
        runner=self.runner(workers=6,start=.4);runner.startup_workers=2;results=[]
        most=[0]
        def look(active):
            ready=sum('native_interface_created'in p.read_text()for p in self.runs.glob('worker_sessions/*/session.jsonl'))
            starting=len(self.engines())-ready
            most[0]=max(most[0],starting)
        runner.run(self.tasks(range(30)),results.append,look);self.assertLessEqual(most[0],2);self.assertGreater(most[0],0)
        self.assertEqual(len(results),30);self.gone()

    def test_the_manifest_file_names_every_match_for_a_resumed_run(self):
        runner=self.runner();results=[]
        with runner.hold_engines():
            for seeds in (range(5),range(5,9)):runner.run(self.tasks(seeds),results.append)
        found={}
        for manifest in self.runs.glob('worker_sessions/*/manifest.txt'):
            fields=manifest.read_text(encoding='utf8').splitlines();self.assertEqual(fields[0],'FM27DW2')
            for i in range((len(fields)-2)//5):found[int(fields[5+5*i])]=i+1
        self.assertEqual(found,{r['seed']:r['index']for r in results})
        # What finished but was never recorded is taken over, not played again.
        again=self.runner();seen=[];tasks=self.tasks(range(9));list(map(lambda t:t.update(config=self.root/'c.bin'),tasks))
        with patch.dict(os.environ,FM27_EXPECTED_DLL_SHA256='test'):again.run(tasks,seen.append)
        self.assertEqual((len(seen),len(self.engines())),(9,2))

    def bounded(self,runner,tasks,results):
        """The run in a thread, so that one that never ends fails the test instead of stopping it."""
        caught=[]
        def go():
            try:
                with runner.hold_engines():runner.run(tasks,results.append)
            except BaseException as error:caught.append(error)
        thread=threading.Thread(target=go,daemon=True);thread.start();thread.join(20);ended=not thread.is_alive()
        if not ended:runner.cancel();thread.join(20)
        self.assertTrue(ended,'the run never ended');self.gone();return caught

    def test_a_full_disk_is_named_when_no_engine_can_start(self):
        with patch.object(warm,'require_space',side_effect=OSError('disk full')):
            caught=self.bounded(self.runner(),self.tasks(range(4)),[])
        self.assertIn('disk full',str(caught))

    def test_a_lane_that_cannot_even_write_down_its_failure_ends_the_run(self):
        real=warm.save
        def save(path,value):
            if path.name in('lifetime.json','failure.json')and value['completed']<value['expected']:raise OSError('disk full')
            return real(path,value)
        with patch.object(warm,'save',save):caught=self.bounded(self.runner(crash=['1']),self.tasks(range(4)),[])
        self.assertIn('disk full',str(caught))

    def test_an_older_host_keeps_its_fixed_lists(self):
        runner=self.runner(able={k:v for k,v in ABLE.items()if k!='event_telemetry_version'});results=[]
        with runner.hold_engines():runner.run(self.tasks(range(5)),results.append);self.gone()
        self.assertEqual(len(results),5)
