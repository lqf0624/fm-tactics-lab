"""A stand-in for the engine host: the same two processes, reading the manifest as the real one does."""
import ctypes,json,os,subprocess,sys,time
from pathlib import Path
args=dict(zip(sys.argv[1::2],sys.argv[2::2]));child='--child'in args
manifest,startup=args['--worker-manifest'],Path(args['--output']);home=Path(os.environ['FAKE_ENGINE_HOME'])
if not child:
    engine=subprocess.Popen([sys.executable,'-S',__file__,'--child','1',*sys.argv[1:]])
    with open(manifest,encoding='utf8')as stream:assert stream.readline()=='FM27DW2\n'
    (home/f'started_{os.getpid()}_{engine.pid}').write_text('')
    sys.exit(engine.wait())
rules=json.loads((home/'rules.json').read_text())
def note(event,**more):
    with startup.open('a')as stream:stream.write(json.dumps(dict(event=event,**more))+'\n')
def close(code):time.sleep(rules.get('linger',0));note('steam_session_cleanup',ok=True);sys.exit(code)
slow=home/'slow_starts'
if slow.exists()and int(slow.read_text()):
    slow.write_text(str(int(slow.read_text())-1));note('activation_still_pending');close(82)
if rules.get('refuse'):close(99)
time.sleep(rules.get('start',0))
note('native_interface_created');note('native_engine_compatibility',compatible=True);note('native_image_fingerprint',sha256='test')
try:stream=open(manifest,encoding='utf8')
except OSError:close(184)
stream.readline();expected=int(stream.readline());index=0
while True:
    fields=[stream.readline().rstrip('\n')for _ in range(5)]
    if not fields[0]:break
    event=ctypes.windll.kernel32.OpenEventW(0x100000,False,args.get('--cancel-event',''))
    if event and ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(event),0)==0:close(86)
    index+=1;log=Path(fields[2]);seed=fields[3]
    if log.exists():close(187)
    if seed in rules.get('crash',()):os._exit(3)
    if seed in rules.get('hang',()):(home/f'hanging_{seed}').write_text('');time.sleep(rules.get('hang_for',60))
    time.sleep(rules.get('match',{}).get(seed,.02))
    broken=home/f'damage_{seed}';text=''
    if broken.exists():broken.unlink();text='{"event":"state","players":[1{"event":"exception"}\n,2]}\n'
    log.write_text('{"event":"host_icu_data_initialized"}\n{"event":"native_engine_bootstrap_returned"}\n'+text)
    done=Path(str(log)+'.tmp');done.write_text(json.dumps(dict(released=True,exit_code=0,index=index,pid=os.getpid())));done.replace(str(log)+'.worker_done')
close(0 if index==expected else 184)
