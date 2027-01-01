"""How an experiment is saved: a log of its finished matches and a small file with everything else.

matches.log only grows: each finished match is one record, written once. experiment.json is replaced
whole at every save and names how much of the log counts. Order of a save:
  1. the new matches are written after the counted part of the log, and flushed to disk;
  2. the rest is written to a temporary file, flushed to disk and renamed to experiment.pending.json;
  3. that is renamed to experiment.json. From here on the new matches count.
Whatever a crash leaves after the counted part is written over by the next save. Those matches are
taken from their own logs or played again when the experiment is resumed.

A record: mark, two lengths, checksum, then the match as the page needs it, as JSON, and the fields that
only the backend's checks use, as compressed JSON. That evidence is nearly the same in every match, so
the first record's evidence is the compression dictionary of all later ones.

Experiments of earlier versions keep their one summary.json (desktop_storage.py).
"""
import json
import os
import struct
import zlib
from operator import itemgetter

from desktop_storage import pack_runs, page_run, publish_summary, write_text_atomic

EXPERIMENT = 'experiment.json'
PENDING = 'experiment.pending.json'
LOG = 'matches.log'
FILES = (LOG, PENDING, EXPERIMENT)
VERSION = 1
MARK = b'\xf7FM\x01'
HEAD = struct.Struct('<4sIII')
EMPTY = {'records': 0, 'bytes': 0}


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def _checksum(page, evidence):
    return zlib.crc32(evidence, zlib.crc32(page, len(page)))


def _record(data, at):
    """The record at a position as (page, evidence, end), or None if there is no whole one."""
    if at + HEAD.size > len(data):
        return None
    mark, first, second, checksum = HEAD.unpack_from(data, at)
    middle = at + HEAD.size + first
    end = middle + second
    if mark != MARK or end > len(data):
        return None
    page, evidence = data[at + HEAD.size:middle], data[middle:end]
    return (page, evidence, end) if _checksum(page, evidence) == checksum else None


def _unpack(evidence, base):
    return (zlib.decompressobj(zdict=base) if base else zlib.decompressobj()).decompress(evidence)


def _append(directory, state, runs):
    """Write the matches the log does not have yet. Returns what counts once experiment.json says so."""
    count = state['records']
    new = sorted((run for run in runs if run['sequence'] > count), key=lambda run: run['sequence'])
    if count + len(new) != len(runs) or any(run['sequence'] != count + i for i, run in enumerate(new, 1)):
        raise ValueError('比赛记录的顺序不完整')
    if not new:
        return state
    with open(os.open(directory / LOG, os.O_RDWR | os.O_CREAT | getattr(os, 'O_BINARY', 0)), 'r+b') as stream:
        base = state['base'] if count else None
        stream.seek(state['bytes'])
        for run in new:
            page = page_run(run)
            evidence = _json({key: value for key, value in run.items()
                              if key not in page or page[key] is not value}).encode('utf8')
            packer = zlib.compressobj(6, zdict=base) if base else zlib.compressobj(6)
            base = base or evidence
            page, evidence = _json(page).encode('utf8'), packer.compress(evidence) + packer.flush()
            stream.write(HEAD.pack(MARK, len(page), len(evidence), _checksum(page, evidence)) + page + evidence)
        stream.truncate()
        stream.flush()
        os.fsync(stream.fileno())
        return {'records': len(runs), 'bytes': stream.tell(), 'base': base}


def save(job):
    """Save an experiment. False if another program holds a file: the last save stands, and it must be tried again."""
    directory = job['_dir']
    state = job.get('_log', EMPTY)
    if 'runs' in job:
        try:
            state = _append(directory, state, job['runs'])
        except PermissionError:
            return False
    rest = {key: value for key, value in job.items() if key != 'runs' and not key.startswith('_')}
    rest['match_log'] = {'version': VERSION, 'records': state['records'], 'bytes': state['bytes']}
    write_text_atomic(directory / PENDING, [_json(rest)], flush=True)
    job['_log'] = state
    return publish_summary(directory, 'experiment')


def load(directory):
    """An experiment without its matches, or None if the folder holds one of an earlier version."""
    if not any((directory / name).exists() for name in (PENDING, EXPERIMENT)):
        return None
    name = EXPERIMENT if publish_summary(directory, 'experiment') else PENDING
    job = json.loads((directory / name).read_text(encoding='utf8'))
    log = job.pop('match_log', None) if isinstance(job, dict) else None
    if not isinstance(log, dict) or log.get('version') != VERSION or not isinstance(job.get('id'), str):
        raise ValueError('实验记录无效')
    job['_log'] = {'records': log['records'], 'bytes': log['bytes']}
    return job


def _read(directory, state):
    """The counted records, each one checked, and the state of the log they were read from.

    Records missing at its end are left out of both. Damage before a whole record is an error.
    """
    if not state['records']:
        return [], state
    with open(directory / LOG, 'rb') as stream:
        data = stream.read(state['bytes'])
    records, at = [], 0
    while record := _record(data, at):
        records.append(record)
        at = record[2]
    if (len(records), at) != (state['records'], state['bytes']):
        after = at
        while (after := data.find(MARK, after + 1)) >= 0:
            if _record(data, after):
                raise ValueError('比赛记录已损坏')
        if len(records) >= state['records']:
            raise ValueError('比赛记录已损坏')
        state = {'records': len(records), 'bytes': at}
    base = _unpack(records[0][1], None) if records else None
    return records, {**state, 'base': base}


def _pages(records):
    return b'[' + b','.join(record[0] for record in records) + b']'


def read_packed(directory, state):
    """The counted matches for the page, in the order they finished, without building them here."""
    records, state = _read(directory, state)
    return pack_runs(_pages(records)), state


def read_runs(directory, state, evidence):
    """The counted matches, with or without their evidence, and the state of the log they were read from."""
    records, state = _read(directory, state)
    base = state.get('base')
    runs = json.loads(_pages(records))
    if evidence:
        for i, run in enumerate(runs):
            run.update(json.loads(_unpack(records[i][1], base) if i else base))
    # By seed, then variant. Two sorts make no temporary tuples, which would set off a slow memory clean-up.
    runs.sort(key=itemgetter('variant'))
    runs.sort(key=itemgetter('seed'))
    return runs, state


def shorten(job, state):
    """Count only the matches that could be read; the others are played again on a resume."""
    job.update(completed=state['records'], validated_runs=0, status='interrupted',
               error='最后几场比赛的记录不完整，继续实验时会重新进行。')
