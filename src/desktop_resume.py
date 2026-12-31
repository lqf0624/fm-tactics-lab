"""Continue an interrupted experiment and recover from engine crashes."""
import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from desktop_warm_batch import inspect_saved_run

MAX_ENGINE_CRASHES = 20  # per run; the same match crashing twice also stops it


def validate_saved_run(job,known,planned,run):
    """Full validation of one finished match against the tactic it was planned with."""
    expected=planned.scenario(run['variant']) if planned else known[run['variant']]
    if job.get('_pool_variants'):expected=job['_pool_variants'][run['variant']][job['_pool_draws'][str(run['seed'])]]
    if inspect_saved_run(job['_dir'],run,expected)['result']!=run['result']:
        raise ValueError(f"已完成比赛结果校验失败：{run['variant']} · 种子 {run['seed']}")


def check_finished_runs(job,known,planned,progress):
    """Hash every saved log; replay the full validation once per tactic.

    Each log passed full validation when it was recorded, so an unchanged hash
    lets the experiment continue. Returns False if the user cancels, otherwise
    the matches still owed a full validation, as (index in the job's runs, run):
    BackgroundCheck works through them while play goes on. Matches before
    job['validated_runs'] had theirs on an earlier resume, so each match is
    checked in full once after the run that recorded it.
    """
    directory=job['_dir'];runs=list(job['runs']);first=set();receipts={}
    for run in runs:
        if run.get('startup_receipt'):receipts.setdefault((run['startup_receipt'],run['startup_receipt_sha256']),run)
    for name,digest in receipts:
        if hashlib.sha256((directory/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('复用宿主启动回执已改变，无法接续此实验')
    def check(run,replay):
        if hashlib.sha256((directory/run['log']).read_bytes()).hexdigest()!=run['log_sha256']:
            raise ValueError(f"已完成比赛日志已改变：{run['variant']} · 种子 {run['seed']}")
        if replay:validate_saved_run(job,known,planned,run)
    work=[];later=[];validated=job.get('validated_runs',0)
    for position,run in enumerate(runs):
        index=None
        if job.get('_pool_variants'):
            index=job['_pool_draws'][str(run['seed'])]
            if run.get('tactic_pool_entry',{}).get('index')!=index:
                raise ValueError('已完成比赛的客队战术与原安排不符')
        key=(run['variant'],index);work.append((run,key not in first))
        if key in first and position>=validated:later.append((position,run))
        first.add(key)
    with ThreadPoolExecutor(8) as pool:
        for start in range(0,len(work),200):
            if job.get('_cancel'):return False
            progress(start,len(work))
            list(pool.map(lambda item:check(*item),work[start:start+200]))
    return later


def idle_priority():
    """Let the calling thread run only when the computer has time to spare. Windows only."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(),-15)
    except (AttributeError,OSError):pass


class BackgroundCheck:
    """Full validation of the remaining finished matches while the experiment plays on.

    One thread at idle priority that rests three times as long as it works, so play
    keeps its speed. job['resume_check'] shows its progress; job['validated_runs']
    records how far it got, so the next resume does not repeat it. A failed check
    stops the experiment through ``stop_run``. finish() must be called before the
    experiment is declared complete: it lets the check run at full speed to its end.
    """
    def __init__(self,job,known,planned,later,lock,stop_run):
        self.job,self.known,self.planned,self.later,self.lock,self.stop_run=job,known,planned,later,lock,stop_run
        self.error=None;self.done=0;self.cancelled=False;self.hurry=threading.Event();self.count=len(job['runs'])
        self.thread=threading.Thread(target=self.run,name='fm27-resume-check',daemon=True)
        with lock:job['resume_check']={'done':0,'total':len(later)}

    def start(self):
        self.thread.start();return self

    def run(self):
        idle_priority()
        for _,run in self.later:
            if self.cancelled or self.job.get('_cancel'):return
            began=time.perf_counter()
            try:validate_saved_run(self.job,self.known,self.planned,run)
            except Exception as error:
                self.error=str(error) if isinstance(error,ValueError) else f"已完成比赛结果校验失败：{run['variant']} · 种子 {run['seed']}（{error!r}）"
                self.stop_run()
                return
            self.done+=1
            with self.lock:self.job['resume_check']['done']=self.done
            if not self.hurry.is_set():self.hurry.wait(min(1.,3*(time.perf_counter()-began)))
        with self.lock:self.job['validated_runs']=self.count

    def finish(self,cancelled):
        """Wait for the check. Returns its error, or None. A cancelled run keeps what was checked."""
        if cancelled:self.cancelled=True
        self.hurry.set()
        if self.thread.is_alive():self.thread.join()
        with self.lock:
            self.job.pop('resume_check',None)
            if self.error is None:
                complete=self.done==len(self.later)
                # Everything before the first unchecked match is validated; when none is left, so is
                # every match that was finished at the resume. Matches played since are owed next time.
                self.job['validated_runs']=self.count if complete else self.later[self.done][0]
        return self.error


def restart_after_crash(job,crashes):
    """Whether to restart after an engine crash. The same seed is replayed, so results stay unbiased."""
    failures=job['failures']
    if job.get('_cancel') or not failures or any(f.get('failure_phase')!='native_session' or not f['errors'][0].startswith('原生会话退出') for f in failures):return False
    for failure in failures:
        key=(failure['variant'],failure['seed']);crashes[key]=crashes.get(key,0)+1
    if max(crashes.values())>1 or sum(crashes.values())>MAX_ENGINE_CRASHES:return False
    job.setdefault('failure_history',[]).extend(failures);job['failures']=[]
    return True
