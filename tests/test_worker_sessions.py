import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('FM27_ENGINE_ROOT',str(ROOT/'build/test-temp'))
sys.path.insert(0,str(ROOT/'src'))
from desktop_warm_batch import DesktopWarmRunner, match_importance_receipt


class MatchImportanceReceiptTests(unittest.TestCase):
 def test_resume_requires_exact_starter_readbacks(self):
  scenario={'match_importance':7}
  receipt={'event':'native_match_importance_readback','requested':7,'verified':True,
           'starters':[[7]*11,[7]*11]}
  self.assertIsNone(match_importance_receipt([],{}))
  self.assertEqual(match_importance_receipt([receipt],scenario),7)
  for rows in ([], [receipt,receipt], [{**receipt,'starters':[[7]*11,[7]*10+[13]]}]):
   with self.subTest(rows=rows),self.assertRaises(ValueError):
    match_importance_receipt(rows,scenario)

class WorkerSessionTests(unittest.TestCase):
 def setUp(self):
  root=ROOT/'build/test-temp';root.mkdir(parents=True,exist_ok=True)
  self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);(self.root/'fm27_native').mkdir()
  (self.root/'fm27_native/FM27Simulator.exe').write_bytes(b'worker-capability-fixture')
  DesktopWarmRunner._capabilities_cache.clear()
 def runner(self,body,code=0):
  result=subprocess.CompletedProcess([],code,json.dumps(body).encode(),b'')
  with patch('desktop_warm_batch.subprocess.run',return_value=result):return DesktopWarmRunner(self.root)
 def test_new_host_keeps_entire_lane_with_or_without_execution(self):
  runner=self.runner(dict(protocol=2,max_jobs=1000000,execution_context_reset=True,per_match_resource_release=True))
  lanes=[list(range(200)),list(range(199))]
  self.assertEqual(runner.session_size(lanes,True),200)
  self.assertEqual(runner.session_size(lanes,False),200)
 def test_legacy_host_preserves_execution_isolation(self):
  runner=self.runner({},79)
  self.assertEqual(runner.session_size([list(range(200))],True),1)
  self.assertEqual(runner.session_size([list(range(200))],False),64)
 def test_missing_cleanup_capability_cannot_enable_reuse(self):
  runner=self.runner(dict(protocol=2,max_jobs=1000000,execution_context_reset=True))
  self.assertFalse(runner.counted_sessions)
  self.assertEqual(runner.session_size([[1,2]],True),1)
 def test_invalid_job_limit_cannot_enable_reuse(self):
  for limit in (0,-1,'1000',True,1000001):
   DesktopWarmRunner._capabilities_cache.clear()
   runner=self.runner(dict(protocol=2,max_jobs=limit,execution_context_reset=True,per_match_resource_release=True))
   self.assertFalse(runner.counted_sessions,limit)
 def test_host_change_invalidates_capability_cache(self):
  self.runner({},79)
  (self.root/'fm27_native/FM27Simulator.exe').write_bytes(b'upgraded-worker')
  runner=self.runner(dict(protocol=2,max_jobs=1000,execution_context_reset=True,per_match_resource_release=True))
  self.assertTrue(runner.counted_sessions)

 def test_limited_startup_still_allows_eight_simultaneous_matches(self):
  # Hosts start a few at a time: up to startup_workers, and a quarter of the logical CPUs.
  runner=self.runner(dict(protocol=2,max_jobs=64,execution_context_reset=True,per_match_resource_release=True))
  runner.workers=8
  matches=threading.Barrier(runner.workers,timeout=8)
  lock=threading.Lock()
  starting=set()
  peak=[0]
  threads=[]

  class Process:
   def __init__(self,command,**kwargs):
    manifest=Path(command[2]).read_text(encoding='utf8').splitlines()
    self.log=Path(manifest[4])
    self.startup=Path(command[4])
    self.pid=int(manifest[5])+1000
    self.stdout=io.BytesIO()
    self.returncode=None
    self.started=threading.Event()
    with lock:
     starting.add(self.pid)
     peak[0]=max(peak[0],len(starting))
    thread=threading.Thread(target=self.simulate)
    threads.append(thread)
    thread.start()

   def simulate(self):
    self.started.wait(.05)
    with lock:starting.remove(self.pid)
    self.startup.write_text('{"event":"native_activation_completed"}\n'
                            '{"event":"native_interface_created"}\n'
                            '{"event":"native_engine_compatibility","compatible":true}\n'
                            '{"event":"native_image_fingerprint","sha256":"test"}\n'
                            '{"event":"steam_session_cleanup","ok":true}\n',encoding='utf8')
    try:
     matches.wait()
    except threading.BrokenBarrierError:
     self.returncode=82
     return
    self.log.write_text('{"event":"host_icu_data_initialized"}\n'
                        '{"event":"native_engine_bootstrap_returned"}\n',encoding='utf8')
    ack=Path(str(self.log)+'.worker_done')
    pending=Path(str(ack)+'.tmp')
    pending.write_text(json.dumps(dict(released=True,exit_code=0,index=1,pid=self.pid)),encoding='utf8')
    pending.replace(ack)
    self.returncode=0

   def poll(self):
    return self.returncode

   def communicate(self):
    return b'',None

  tasks=[dict(path=self.root/f'{seed}.jsonl',config=self.root/'input.bin',seed=seed,
              scenario={},variant='B',event_details=False) for seed in range(8)]
  checked=[]
  with patch('desktop_warm_batch.subprocess.Popen',side_effect=Process),\
       patch('desktop_warm_batch.own_child_processes'),\
       patch('desktop_warm_batch.require_space'),\
       patch.object(runner,'postprocess',side_effect=lambda task,*_:task['seed']):
   try:runner.run(tasks,checked.append)
   finally:
    for thread in threads:thread.join()
  import os
  self.assertLessEqual(peak[0],max(1,min(runner.startup_workers,(os.cpu_count() or 2)//4)))
  self.assertEqual(sorted(checked),list(range(8)))

 def slow_start_run(self,slow_starts,attempts=6,damaged=()):
  """Two sessions of two matches (seeds 0 and 2, 1 and 3); the first session's engine gives up activating ``slow_starts`` times.

  ``damaged`` maps a seed to how many times its finished file has an engine exception written inside a line."""
  damaged=dict(damaged)
  runner=self.runner(dict(protocol=2,max_jobs=64,execution_context_reset=True,per_match_resource_release=True))
  runner.workers=2;runner.start_backoff=.01;runner.start_attempts=attempts
  threads=[];starts={};lock=threading.Lock()

  class Process:
   def __init__(self,command,**kwargs):
    manifest=Path(command[2]).read_text(encoding='utf8').splitlines()
    self.logs=[Path(manifest[4+5*index]) for index in range(int(manifest[1]))]
    self.startup=Path(command[4]);self.stdout=io.BytesIO();self.returncode=None
    first=int(manifest[5]);self.seeds=[int(manifest[5+5*index]) for index in range(int(manifest[1]))]
    with lock:
     starts[first]=starts.get(first,0)+1
     self.slow=first==0 and starts[first]<=slow_starts
    thread=threading.Thread(target=self.simulate);threads.append(thread);thread.start()
   def simulate(self):
    if self.slow:
     self.startup.write_text('{"event":"activation_still_pending","word":1}\n'
                             '{"event":"steam_session_cleanup","ok":true}\n',encoding='utf8')
     self.returncode=82
     return
    self.startup.write_text('{"event":"native_interface_created"}\n'
                            '{"event":"native_engine_compatibility","compatible":true}\n'
                            '{"event":"native_image_fingerprint","sha256":"test"}\n'
                            '{"event":"steam_session_cleanup","ok":true}\n',encoding='utf8')
    for index,log in enumerate(self.logs):
     with lock:
      broken=damaged.get(self.seeds[index],0)>0
      if broken:damaged[self.seeds[index]]-=1
     log.write_text('{"event":"host_icu_data_initialized"}\n{"event":"native_engine_bootstrap_returned"}\n'
                    +('{"event":"state","players":[1{"event":"exception","code":"0x80000004"}\n,2]}\n' if broken else ''),encoding='utf8')
     ack=Path(str(log)+'.worker_done');pending=Path(str(ack)+'.tmp')
     pending.write_text(json.dumps(dict(released=True,exit_code=0,index=index+1,pid=1)),encoding='utf8')
     pending.replace(ack)
    self.returncode=0
   def poll(self):return self.returncode
   def communicate(self):return b'',None

  tasks=[dict(path=self.root/f'{seed}.jsonl',config=self.root/'input.bin',seed=seed,
              scenario={},variant='B',event_details=False) for seed in range(4)]
  results=[];error=None
  with patch('desktop_warm_batch.subprocess.Popen',side_effect=Process),\
       patch('desktop_warm_batch.own_child_processes'),\
       patch('desktop_warm_batch.require_space'),\
       patch.object(runner,'postprocess',side_effect=lambda task,*_:task['seed']):
   try:runner.run(tasks,results.append)
   except (RuntimeError,ValueError) as caught:error=caught
   finally:
    for thread in threads:thread.join()
  return runner,results,error,starts

 def test_a_damaged_match_file_replays_only_that_match(self):
  # The first match of a session also carries the engine's start-up record, so it is tested as well as a later one.
  for damaged,expected in (({2:1},{0:1,1:1,2:1}),({0:1},{0:2,1:1}),({0:2,2:1},{0:3,1:1})):
   with self.subTest(damaged=damaged):
    runner,results,error,starts=self.slow_start_run(0,damaged=damaged)
    self.assertEqual((error,sorted(results),starts),(None,[0,1,2,3],expected))
    self.assertEqual(runner.replays,{f'{seed}.jsonl':times for seed,times in damaged.items()})
    # The damaged file stays beside the new one.
    for seed,times in damaged.items():
     self.assertEqual(len(list(self.root.glob(f'{seed}*.jsonl'))),times+1)
   for path in self.root.glob('[0-9]*.jsonl*'):path.unlink()

 def test_a_match_file_damaged_every_time_still_fails_the_run(self):
  runner,results,error,starts=self.slow_start_run(0,damaged={2:99})
  self.assertIsInstance(error,ValueError)
  # Played once in its session and twice more; the third damaged file ends the run.
  self.assertEqual((starts[2],runner.replays),(2,{'2.jsonl':3}))
  self.assertNotIn(2,results)

 def test_a_slow_start_is_started_again_without_stopping_the_others(self):
  runner,results,error,starts=self.slow_start_run(3)
  self.assertIsNone(error)
  self.assertEqual(sorted(results),[0,1,2,3])
  self.assertEqual((runner.start_retries,starts),(3,{0:4,1:1}))
  # Every attempt keeps its own record.
  self.assertEqual(sum(bool(record.get('start_retried')) for record in runner.session_diagnostics),3)

 def test_a_run_without_slow_starts_does_no_retry(self):
  runner,results,error,starts=self.slow_start_run(0)
  self.assertEqual((error,sorted(results),runner.start_retries,starts),(None,[0,1,2,3],0,{0:1,1:1}))

 def test_a_start_that_never_succeeds_fails_as_before(self):
  runner,results,error,starts=self.slow_start_run(99,attempts=3)
  self.assertIn('激活超时',str(error))
  self.assertEqual((runner.start_retries,starts[0]),(2,3))
  failed=[run for run in results if isinstance(run,dict)]
  self.assertEqual([(run['seed'],run['failed']) for run in failed],[(0,True)])

 def test_a_slow_close_after_every_match_is_not_a_failed_match(self):
  runner=self.runner(dict(protocol=2,max_jobs=64,execution_context_reset=True,per_match_resource_release=True))
  runner.workers=1;runner.cleanup_timeout=.05

  class Process:
   def __init__(self,command,**kwargs):
    manifest=Path(command[2]).read_text(encoding='utf8').splitlines()
    log=Path(manifest[4]);self.stdout=io.BytesIO();self.returncode=None
    Path(command[4]).write_text('{"event":"native_interface_created"}\n'
                                '{"event":"native_engine_compatibility","compatible":true}\n'
                                '{"event":"native_image_fingerprint","sha256":"test"}\n',encoding='utf8')
    log.write_text('{"event":"host_icu_data_initialized"}\n{"event":"native_engine_bootstrap_returned"}\n',encoding='utf8')
    Path(str(log)+'.worker_done').write_text(json.dumps(dict(released=True,exit_code=0,index=1,pid=1)),encoding='utf8')
   def poll(self):return self.returncode
   def kill(self):self.returncode=1
   def wait(self,timeout=None):return self.returncode
   def communicate(self):return b'',None

  tasks=[dict(path=self.root/'7.jsonl',config=self.root/'input.bin',seed=7,scenario={},variant='B',event_details=False)]
  results=[]
  with patch('desktop_warm_batch.subprocess.Popen',side_effect=Process),\
       patch('desktop_warm_batch.own_child_processes'),\
       patch('desktop_warm_batch.require_space'),\
       patch('desktop_warm_batch.MatchCancellation'),\
       patch.object(runner,'postprocess',side_effect=lambda task,*_:task['seed']):
   runner.run(tasks,results.append)
  self.assertEqual(results,[7])
  self.assertIn('warning',runner.session_diagnostics[0])

class WorkerResourceTests(unittest.TestCase):
 def test_high_core_machine_uses_one_worker_per_logical_cpu(self):
  from fm27_batch import resource_limits
  result=resource_limits(24,14*1024**3)
  self.assertEqual(result['maximum'],256)
  self.assertEqual(result['resource_suggested_maximum'],24)
  self.assertEqual(result['recommended'],24)
  self.assertEqual(result['logical_processors'],24)
  self.assertEqual(resource_limits(24,1024**3)['logical_processors'],24)
 def test_cpu_and_current_free_memory_both_limit_parallelism(self):
  from fm27_batch import resource_limits
  # About 345 MiB per worker after a 2 GiB reserve.
  self.assertEqual(resource_limits(24,5*1024**3)['resource_suggested_maximum'],8)
  self.assertEqual(resource_limits(8,32*1024**3)['resource_suggested_maximum'],8)
  self.assertEqual(resource_limits(2,1*1024**3)['resource_suggested_maximum'],1)

 def test_manual_limit_does_not_shrink_on_a_low_memory_machine(self):
  from fm27_batch import resource_limits
  result=resource_limits(2,1024**3)
  self.assertEqual(result['maximum'],256)
  self.assertEqual(result['recommended'],1)
