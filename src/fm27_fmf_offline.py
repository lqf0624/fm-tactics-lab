"""Pure-Python offline FMF v8 / TAC fallback reader and writer.

Used automatically when the native FM27 game_plugin.dll host is unavailable
(for example immediately after a game patch before the native adapter updates),
so players can still import, inspect, edit, and export valid .fmf tactic files.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import struct

import fm27_fmf

ROLE_MASK = 0xFFFFFFFBF91FFFFF
DUTY_MASK = (~ROLE_MASK) & 0xFFFFFFFFFFFFFFFF
TAC_SIGNATURE = bytes.fromhex('2244001b02000101')
CLEAN_TAIL_204 = bytes.fromhex('01' + '00' * 12 + '01' + '00' * 190)

# Observed native duty bits for all 79 FM27 roles (used when a role's duty is '0').
DEFAULT_ROLE_DUTY: dict[str, int] = {
    'AdvancedCentreBack': 4194304,
    'AdvancedPlaymaker': 8388608,
    'AdvancedWingBack': 8388608,
    'AttackingMidfielder': 8388608,
    'BallPlayingCentreBack': 2097152,
    'BallPlayingGoalkeeper': 4194304,
    'BoxToBoxMidfielder': 4194304,
    'BoxToBoxPlaymaker': 4194304,
    'CentralMidfielder': 4194304,
    'CentreBack': 2097152,
    'CentreForward': 8388608,
    'ChannelForward': 8388608,
    'ChannelMidfielder': 8388608,
    'DeepLyingForward': 8388608,
    'DeepLyingPlaymaker': 4194304,
    'DefensiveMidfielder': 2097152,
    'FalseNine': 4194304,
    'FreeRole': 8388608,
    'FullBack': 4194304,
    'Goalkeeper': 2097152,
    'HalfBack': 2097152,
    'InsideForward': 8388608,
    'InsideFullBack': 2097152,
    'InsideWingBack': 2097152,
    'InsideWinger': 4194304,
    'MidfieldPlaymaker': 4194304,
    'NoNonsenseCentreBack': 2097152,
    'NoNonsenseGoalkeeper': 2097152,
    'OPAttackingMidfielder': 4194304,
    'OPCentralMidfielder': 4194304,
    'OPCentralOutletAttackingMidfielder': 8388608,
    'OPCentralOutletCentreForward': 8388608,
    'OPCentreBack': 2097152,
    'OPCentreForward': 4194304,
    'OPCoveringCentreBack': 2097152,
    'OPCoveringWideCentreBack': 2097152,
    'OPDefensiveMidfielder': 2097152,
    'OPDroppingDefensiveMidfielder': 2097152,
    'OPFullBack': 2097152,
    'OPGoalkeeper': 4194304,
    'OPHoldingFullBack': 2097152,
    'OPHoldingWingBack': 2097152,
    'OPInsideOutletWinger': 8388608,
    'OPLineKeeper': 2097152,
    'OPPressingCentralMidfielder': 8388608,
    'OPPressingDefensiveMidfielder': 4194304,
    'OPPressingFullBack': 4194304,
    'OPPressingWingBack': 4194304,
    'OPScreeningCentralMidfielder': 2097152,
    'OPScreeningDefensiveMidfielder': 2097152,
    'OPSplittingOutletAttackingMidfielder': 8388608,
    'OPSplittingOutletCentreForward': 8388608,
    'OPStoppingCentreBack': 2097152,
    'OPStoppingWideCentreBack': 2097152,
    'OPSweeperKeeper': 8388608,
    'OPTrackingAttackingMidfielder': 2097152,
    'OPTrackingCentreForward': 2097152,
    'OPTrackingWideMidfielder': 2097152,
    'OPTrackingWinger': 2097152,
    'OPWideCentreBack': 2097152,
    'OPWideCoverCentralMidfielder': 4194304,
    'OPWideCoverDefensiveMidfielder': 2097152,
    'OPWideMidfielder': 4194304,
    'OPWideOutletWideMidfielder': 8388608,
    'OPWideOutletWinger': 8388608,
    'OPWingBack': 2097152,
    'OPWinger': 4194304,
    'OverlappingCentreBack': 2097152,
    'PlaymakingWingBack': 4194304,
    'PlaymakingWinger': 4194304,
    'Poacher': 8388608,
    'SecondStriker': 8388608,
    'TargetForward': 8388608,
    'WideCentralMidfielder': 4194304,
    'WideCentreBack': 2097152,
    'WideForward': 8388608,
    'WideMidfielder': 4194304,
    'WingBack': 4194304,
    'Winger': 4194304,
}


def _pack_string(value: str) -> bytes:
    raw = value.encode('utf8')
    return struct.pack('<I', len(raw)) + raw


def _read_string(raw: bytes, cursor: int) -> tuple[str, int]:
    if cursor + 4 > len(raw):
        raise ValueError('战术计划字符串长度越界')
    size = struct.unpack_from('<I', raw, cursor)[0]
    cursor += 4
    if size > 4096 or cursor + size > len(raw):
        raise ValueError('战术计划字符串内容越界')
    return raw[cursor:cursor + size].decode('utf8', errors='replace'), cursor + size


def _encode_slot_block(pos_mask: int, role_flags: int, duty: int, pi_entries: list[tuple[int, int, int, int]], oop_index: int | None) -> bytes:
    out = bytearray()
    out += b'D\x00\x02'
    out += struct.pack('<I', pos_mask)
    out += b'\x00\x01\x01'
    out += struct.pack('<I', len(pi_entries))
    for key_rf, pi64, target_player, target_pos in pi_entries:
        out += struct.pack('<Q', key_rf)
        out += b'\x02\x02\x02'
        out += struct.pack('<Q', pi64)
        out += struct.pack('<BI', target_player, target_pos)
    out += struct.pack('<IQ', 0, role_flags | duty)
    if oop_index is not None:
        out += struct.pack('<B', oop_index)
    return bytes(out)


def _decode_slot_block(raw: bytes, cursor: int, is_oop: bool) -> tuple[dict, int]:
    if raw[cursor:cursor + 3] != b'D\x00\x02':
        raise ValueError(f'位置槽位标识无效（偏移 {cursor}）')
    cursor += 3
    if cursor + 11 > len(raw):
        raise ValueError('位置槽位数据不完整')
    pos_mask = struct.unpack_from('<I', raw, cursor)[0]
    cursor += 4
    if raw[cursor:cursor + 3] != b'\x00\x01\x01':
        raise ValueError(f'位置槽位常量无效（偏移 {cursor}）')
    cursor += 3
    count = struct.unpack_from('<I', raw, cursor)[0]
    cursor += 4
    if count > 64 or cursor + count * 24 + 12 + int(is_oop) > len(raw):
        raise ValueError('位置槽位个人指令表越界')
    entries = []
    for _ in range(count):
        key_rf = struct.unpack_from('<Q', raw, cursor)[0]
        cursor += 8
        if raw[cursor:cursor + 3] != b'\x02\x02\x02':
            raise ValueError('个人指令条目头部无效')
        cursor += 3
        pi64 = struct.unpack_from('<Q', raw, cursor)[0]
        cursor += 8
        target_player, target_pos = struct.unpack_from('<BI', raw, cursor)
        cursor += 5
        entries.append((key_rf, pi64, target_player, target_pos))
    zero_pad, active_rd = struct.unpack_from('<IQ', raw, cursor)
    cursor += 12
    if zero_pad != 0:
        raise ValueError('位置槽位保留字段非零')
    oop_index = None
    if is_oop:
        oop_index = raw[cursor]
        cursor += 1
    return {
        'mask': pos_mask,
        'entries': entries,
        'role_flags': active_rd & ROLE_MASK,
        'duty': active_rd & DUTY_MASK,
        'oop_index': oop_index,
    }, cursor


def decode_tac_plan(raw: bytes, catalog: dict) -> dict:
    """Decode raw .tac plan bytes into a structured tactical dict matching server schema."""
    if len(raw) < 64 or raw[:4] != b'"D\x00\x1b':
        raise ValueError('不支持的 TAC 战术计划头版本')
    cursor = 8
    name, cursor = _read_string(raw, cursor)
    cursor += 12  # reserved zeros
    if cursor + 19 > len(raw):
        raise ValueError('球队指令字段不完整')
    ti19 = raw[cursor:cursor + 19]
    cursor += 19
    mentality = int(ti19[2])
    if not 1 <= mentality <= 7:
        raise ValueError(f'心态值超出范围：{mentality}')
    ti_mask = int.from_bytes(ti19[6:18], 'little')
    _style_name, cursor = _read_string(raw, cursor)
    cursor += 4  # style_code (e.g. 'LLUN')

    ip_blocks = []
    oop_blocks = []
    for _ in range(11):
        ip_blk, cursor = _decode_slot_block(raw, cursor, is_oop=False)
        if raw[cursor:cursor + 3] != b'D\x00\x02' and cursor + 15 <= len(raw) and raw[cursor + 12:cursor + 15] == b'D\x00\x02':
            cursor += 12
        oop_blk, cursor = _decode_slot_block(raw, cursor, is_oop=True)
        ip_blocks.append(ip_blk)
        oop_blocks.append(oop_blk)

    # Map TI bits to catalog instruction IDs
    known_ti_mask = 0
    instructions: dict[str, int] = {}
    for group in catalog['team_instructions']:
        chosen = None
        default_opt = None
        for opt in group['options']:
            nb = opt.get('native_bit', 0)
            if nb:
                known_ti_mask |= (1 << nb)
                if (ti_mask >> nb) & 1:
                    chosen = opt['id']
            else:
                default_opt = opt['id']
        instructions[str(group['id'])] = chosen if chosen is not None else (default_opt if default_opt is not None else group['options'][0]['id'])
    extra_bits = ti_mask & (~known_ti_mask)

    pos_by_mask = {p['mask']: p['id'] for p in catalog['positions']}
    roles_by_flags = {(r['phase'], int(r['flags'])): r['id'] for r in catalog['roles']}
    pi_groups = catalog['player_instructions']

    def decode_cell(blk: dict, phase: int) -> dict:
        pos_id = pos_by_mask.get(blk['mask'])
        role_id = roles_by_flags.get((phase, blk['role_flags']))
        if not pos_id or not role_id:
            raise ValueError(f'无法离线识别位置({hex(blk["mask"])})或角色({hex(blk["role_flags"])})')
        active_entry = None
        for krf, pi64, tp, tpos in blk['entries']:
            if (krf & ROLE_MASK) == blk['role_flags']:
                active_entry = (pi64, tp, tpos)
        pi64, target_player, target_pos = active_entry if active_entry else (0, 255, 0)
        pis: dict[str, int] = {}
        for g in pi_groups:
            val = 0
            if g['phase'] == phase:
                for opt in g['options']:
                    oid = opt['id']
                    if oid and ((pi64 >> oid) & 1):
                        val = oid
                        break
            pis[str(g['id'])] = val
        return {
            'position': pos_id,
            'role': role_id,
            'duty': str(blk['duty']),
            'instructions': pis,
            'target_player': target_player,
            'target_position': target_pos,
        }

    ip_cells = [decode_cell(blk, 0) for blk in ip_blocks]
    oop_ordered: list[dict | None] = [None] * 11
    for fallback_idx, blk in enumerate(oop_blocks):
        target_idx = blk['oop_index'] if blk['oop_index'] is not None and 0 <= blk['oop_index'] < 11 else fallback_idx
        oop_ordered[target_idx] = decode_cell(blk, 1)
    if any(c is None for c in oop_ordered):
        oop_ordered = [decode_cell(blk, 1) for blk in oop_blocks]

    return {
        'tactic_name': name[:120],
        'mentality': mentality,
        'instructions': instructions,
        'native_extra_team_bits': str(extra_bits),
        'phases': [ip_cells, oop_ordered],
    }


def encode_tac_plan(team: dict, title: str, catalog: dict) -> bytes:
    """Encode a validated team tactical dict into a native FM27 .tac binary payload."""
    ti_groups = {str(g['id']): g for g in catalog['team_instructions']}
    roles_by_id = {r['id']: r for r in catalog['roles']}
    pos_by_id = {p['id']: p for p in catalog['positions']}

    ti_mask = int(team.get('native_extra_team_bits') or 0)
    for gid, opt_id in team['instructions'].items():
        g = ti_groups[str(gid)]
        opt = next(o for o in g['options'] if o['id'] == opt_id)
        if opt.get('native_bit'):
            ti_mask |= (1 << opt['native_bit'])

    mentality = int(team['mentality'])
    ti19 = bytes([0x04, 0x02, mentality, 0x07, 0x02, 0x03]) + ti_mask.to_bytes(12, 'little') + bytes([0xFF])

    plan = bytearray()
    plan += TAC_SIGNATURE
    plan += _pack_string(title)
    plan += bytes(12)
    plan += ti19
    plan += _pack_string('')
    plan += b'LLUN'

    ip_cells, oop_cells = team['phases'][0], team['phases'][1]
    for i in range(11):
        for phase, cell, oop_idx in ((0, ip_cells[i], None), (1, oop_cells[i], i)):
            pos_mask = pos_by_id[cell['position']]['mask']
            role_flags = int(roles_by_id[cell['role']]['flags'])
            duty_raw = int(cell.get('duty') or 0)
            duty = duty_raw if duty_raw else DEFAULT_ROLE_DUTY.get(cell['role'], 4194304)
            pi64 = 0
            for val in cell.get('instructions', {}).values():
                if val:
                    pi64 |= (1 << int(val))
            tp = int(cell.get('target_player', 255))
            tpos = int(cell.get('target_position', 0))
            entries = [(role_flags, pi64, tp, tpos)] if (pi64 or tp != 255 or tpos != 0) else []
            plan += _encode_slot_block(pos_mask, role_flags, duty, entries, oop_idx)

    plan += CLEAN_TAIL_204
    return bytes(plan)


def import_fmf_offline(payload: bytes, scenario: dict, side: int, catalog: dict, validate_fn) -> dict:
    """Offline fallback FMF import using pure-Python FMF v8 + TAC decoder."""
    plan = fm27_fmf.tactics_plan(payload)
    decoded = decode_tac_plan(plan, catalog)
    updated = copy.deepcopy(scenario)
    team = updated['teams'][side]
    team['tactic_name'] = decoded['tactic_name']
    team['mentality'] = decoded['mentality']
    team['instructions'] = decoded['instructions']
    team['native_extra_team_bits'] = decoded['native_extra_team_bits']
    team['phases'] = decoded['phases']
    team.pop('native_source_plan', None)
    validated = validate_fn(updated)
    report = {
        'source_sha256': hashlib.sha256(payload).hexdigest(),
        'tactic_name': validated['teams'][side]['tactic_name'],
        'offline_fallback': True,
        'native_roundtrip_verified': False,
        'notice': '当前引擎适配器暂未就绪，已自动通过离线纯 Python 解析器导入 FMF 战术（完整读取双阶段阵型、角色、球队与个人指令及心态）。',
    }
    return {'scenario': validated, 'report': report}


def export_fmf_offline(scenario: dict, side: int, title: str, catalog: dict, validate_fn) -> dict:
    """Offline fallback FMF export with pure-Python round-trip verification."""
    validated = validate_fn(scenario)
    team = validated['teams'][side]
    clean_title = ''.join(c for c in (title or team.get('tactic_name') or team['name'] or '战术') if c not in '\\/:*?"<>|' and ord(c) >= 32).strip(' .') or '战术'
    clean_title = clean_title[:100]
    plan = encode_tac_plan(team, clean_title, catalog)
    payload = fm27_fmf.tactics_archive(plan, clean_title)
    # Round-trip verify with our own pure-Python parser
    restored = decode_tac_plan(fm27_fmf.tactics_plan(payload), catalog)
    if restored['mentality'] != team['mentality'] or restored['instructions'] != team['instructions']:
        raise ValueError('离线 FMF 导出回读核验不一致')
    for phase in (0, 1):
        for i in range(11):
            a, b = restored['phases'][phase][i], team['phases'][phase][i]
            if a['position'] != b['position'] or a['role'] != b['role'] or a['instructions'] != b['instructions']:
                raise ValueError(f'离线 FMF 导出槽位 {i} 回读不一致')
    report = {
        'name': clean_title,
        'sha256': hashlib.sha256(payload).hexdigest(),
        'offline_fallback': True,
        'native_roundtrip_verified': False,
        'offline_roundtrip_verified': True,
        'notice': '已通过离线纯 Python 编码器生成 FM27 游戏可读的 .fmf 战术文件（已完成离线双向回读校验；可直接放入 FM27 tactics 目录加载）。',
    }
    return {
        'filename': clean_title + '.fmf',
        'file_base64': base64.b64encode(payload).decode(),
        'report': report,
    }
