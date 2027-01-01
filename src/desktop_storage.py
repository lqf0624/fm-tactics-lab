"""Storage limits for rebuildable save research and desktop preparation."""
from pathlib import Path
import base64
import shutil
import json
import os
import tempfile
import time
import zlib

GIB = 1024**3
RESERVE_BYTES = 20 * GIB
SAVE_RESERVE_BYTES = 2 * GIB

def require_space(path, additional_bytes=0, *, reserve_bytes=RESERVE_BYTES):
    target = Path(path).resolve()
    p = target
    while not p.exists():p=p.parent
    free=shutil.disk_usage(p).free
    needed = reserve_bytes + additional_bytes
    if free < needed:
        raise ValueError(f'数据目录磁盘空间不足。{p.anchor} 剩余 {free/GIB:.1f} GiB，本操作需要 {needed/GIB:.1f} GiB。'
                         f'写入目录：{target}。可在桌面版设置中更改数据目录，或用 --data-dir 指定。')

def bounded_output(path,limit_bytes=256*1024**2):
    folder=Path(path)
    size=sum(p.stat().st_size for p in folder.rglob('*')if p.is_file())if folder.exists()else 0
    if size>limit_bytes:raise ValueError('本次准备目录超过256 MB上限，请先核查中间文件')
    require_space(folder, limit_bytes-size, reserve_bytes=SAVE_RESERVE_BYTES)

def windows_file_busy(error):
    return isinstance(error, PermissionError) and getattr(error, 'winerror', None) in (5, 32, 33)


def replace_file(source, target, timeout=2):
    deadline = time.monotonic() + timeout
    delay = .015
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError as error:
            if not windows_file_busy(error) or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(.15, delay * 2)


def write_text_atomic(path, parts, flush=False):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.', suffix='.tmp',
                                         delete=False, mode='w', encoding='utf8')
    temporary = Path(stream.name)
    try:
        with stream:
            stream.writelines(parts)
            if flush:
                stream.flush()
                os.fsync(stream.fileno())
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def job_json_parts(job, cache):
    """Serialize a job, encoding each accepted (immutable) run only once.

    Re-encoding every earlier run at each save made recording quadratic in
    the number of matches. `cache` maps (variant, seed) to the encoded run.
    """
    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    parts = []
    for key, value in job.items():
        if key.startswith('_'):
            continue
        parts.append((',\n' if parts else '{\n') + encode(key) + ':')
        if key != 'runs':
            parts.append(encode(value))
            continue
        encoded = []
        for run in value:
            identity = (run['variant'], run['seed'])
            text = cache.get(identity)
            if text is None:
                text = cache[identity] = encode(run)
            encoded.append(text)
        parts.append('[' + ',\n'.join(encoded) + ']')
    parts.append('\n}' if parts else '{}')
    return parts


# Experiments of earlier versions are one summary.json; newer ones are saved by desktop_match_log.py.
# Two derived files stand beside each summary.json: everything but the matches, for the list of
# experiments, and the matches without the fields only the backend's checks use, for the page.
# Both name the size and time of the summary they were made from. They can be deleted at any time.
HISTORY_INDEX = 'summary.index.json'
HISTORY_MATCHES = 'summary.matches.json'
HISTORY_VERSION = 1
# Execution evidence and bookkeeping of a match. summary.json keeps them; the page never reads them.
EVIDENCE_FIELDS = frozenset((
    'timings', 'startup_receipt', 'startup_receipt_sha256', 'engine_dll_sha256', 'collector_sha256', 'log_sha256',
    'validation_scope', 'elapsed_scope', 'native_elapsed_scope', 'native_elapsed_seconds', 'engine_compatibility',
    'worker_pid', 'postprocess_seconds', 'postprocess_queue_seconds', 'generated_plans', 'retry_errors',
    'worker_job_index', 'recovered_from_disk', 'runtime_mode'))


def page_run(run):
    """A finished match as the page needs it. The page shows only each team's range of execution scores."""
    kept = {key: value for key, value in run.items() if key not in EVIDENCE_FIELDS}
    if kept.get('experimental_execution'):
        teams = []
        for side in kept['experimental_execution']:
            players = [{'input_ca': player['input_ca'], 'overall': player.get('overall')}
                       for player in side.get('players') or () if 'input_ca' in player]
            if len(players) > 2 and all(type(player['overall']) is int for player in players):
                players.sort(key=lambda player: player['overall'])
                players = [players[0], players[-1]]
            teams.append({'players': players})
        kept['experimental_execution'] = teams
    return kept


def pack_runs(text):
    """The matches' JSON, compressed, as the page receives it. The compressed data carries its own checksum."""
    return base64.b64encode(zlib.compress(text, 1)).decode('ascii')


def unpack_runs(packed):
    return zlib.decompress(base64.b64decode(packed, validate=True))


def summary_stamp(directory):
    details = (directory / 'summary.json').stat()
    return [HISTORY_VERSION, details.st_size, details.st_mtime_ns]


def read_summary(path):
    job = json.loads(path.read_text(encoding='utf8'))
    if not isinstance(job, dict) or not isinstance(job.get('runs'), list) or not isinstance(job.get('id'), str):
        raise ValueError('实验记录无效')
    return job


def read_history_file(directory, name, kind):
    """A derived file's content, or None if it is missing, damaged or older than the summary."""
    try:
        saved = json.loads((directory / name).read_text(encoding='utf8'))
        if saved['summary'] == summary_stamp(directory) and isinstance(saved['content'], kind):
            return saved['content']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def read_history_index(directory):
    job = read_history_file(directory, HISTORY_INDEX, dict)
    return job if job and isinstance(job.get('id'), str) and 'runs' not in job else None


def write_history_files(directory, job, stamp=None):
    """Write both derived files. Without them the summary is read instead, so a failure is no error."""
    def write(name, content):
        write_text_atomic(directory / name, [json.dumps({'summary': stamp, 'content': content},
                                                        ensure_ascii=False, separators=(',', ':'))])
    try:
        stamp = stamp or summary_stamp(directory)
        write(HISTORY_MATCHES, pack_runs(json.dumps([page_run(run) for run in job['runs']],
                                                    ensure_ascii=False, separators=(',', ':')).encode('utf8')))
        write(HISTORY_INDEX, {key: value for key, value in job.items() if key != 'runs' and not key.startswith('_')})
    except (OSError, AttributeError, KeyError, TypeError):
        pass


def read_page_runs(directory, packed=False):
    """The matches of a saved experiment for its tables, or packed for the page."""
    saved = read_history_file(directory, HISTORY_MATCHES, str)
    try:
        text = unpack_runs(saved) if saved is not None else None
    except (ValueError, zlib.error):
        text = None
    if text is None:
        stamp = summary_stamp(directory)
        job = read_summary(directory / 'summary.json')
        write_history_files(directory, job, stamp)
        runs = [page_run(run) for run in job['runs']]
        if not packed:
            return runs
        return pack_runs(json.dumps(runs, ensure_ascii=False, separators=(',', ':')).encode('utf8'))
    return saved if packed else json.loads(text)


def write_json_atomic(path, data):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.', suffix='.tmp',
                                         delete=False, mode='w', encoding='utf8')
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def publish_summary(directory, name='summary'):
    pending = directory / f'{name}.pending.json'
    try:
        replace_file(pending, directory / f'{name}.json', timeout=.12)
    except FileNotFoundError:
        return True
    except PermissionError as error:
        if windows_file_busy(error):
            return False
        raise
    return True
