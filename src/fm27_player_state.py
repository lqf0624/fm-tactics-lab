"""UID-bound match state and verification of the three native readbacks."""

from collections import Counter

import fm27_profiles as profiles


FIELDS = tuple(profiles.CONTROLLED_START)
STAGES = ("applied", "prepared", "finished")
RAW_FIELDS = (*FIELDS, "team_cohesion_raw", "runtime_morale")
FAVORABLE_MORALE = 16


def roster(teams):
    players = {}
    for side, team in enumerate(teams):
        count = team.get("roster_size", len(team["players"]))
        order = team["lineup"] + [i for i in range(count) if i not in team["lineup"]]
        for slot, index in enumerate(order):
            player = team["players"][index]
            uid = player.get("source_uid")
            if type(uid) is not int or uid <= 0 or uid in players:
                raise ValueError("赛前状态需要双方名单中唯一的存档球员 UID")
            players[uid] = (side, slot, player)
    return players


def normalize(values, teams, *, morale_fallback=False):
    players = roster(teams)
    if not isinstance(values, dict) or set(values) != {str(uid) for uid in players}:
        raise ValueError("赛前状态的 UID 必须与双方当场名单一致")
    result = {}
    for uid, (side, _, player) in players.items():
        state = values[str(uid)]
        if not isinstance(state, dict) or set(state) - set(FIELDS):
            raise ValueError(f"未知赛前状态字段，UID {uid}")
        known = profiles.normalize({name: value for name, value in state.items() if value is not None})
        result[str(uid)] = {field: known.get(field) for field in FIELDS}
        player["native_profile"].update(effective_inputs(result[str(uid)], morale_fallback))
        for squad_player in teams[side].get("squad", ()):
            if squad_player["source_uid"] == uid:
                squad_player["native_profile"] = player["native_profile"].copy()
                break
    return result


def effective_inputs(values, morale_fallback):
    known = {field: value for field, value in values.items() if value is not None}
    if morale_fallback:
        known.setdefault("morale", FAVORABLE_MORALE)
    return known


def collect(rows, scenario):
    """Verify native identity and applied values, preserving native preparation changes."""
    requested = scenario.get("save_player_state")
    if requested is None:
        return None
    players = roster(scenario["teams"])
    generated = "native_generation" in scenario
    identities = {(side, uid if generated else player["native_id"]): uid
                  for uid, (side, _, player) in players.items()}
    snapshots = [(i, row) for i, row in enumerate(rows)
                 if row.get("event") == "native_player_state_snapshot"]
    schemas = {row.get("schema") for _, row in snapshots}
    if tuple(row.get("stage") for _, row in snapshots) != STAGES or schemas not in ({3}, {4}):
        raise ValueError("缺少按顺序记录的写入后、准备后和终场原生回读")
    schema, = schemas
    if not any(row.get("event") == "natural_match_finished" and row.get("full_match_completed") is True
               for row in rows[snapshots[-1][0] + 1:]):
        raise ValueError("球员状态快照缺少自然终场")
    result = {str(uid): {"side": side, "name": player["name"], "input": requested[str(uid)]}
              for uid, (side, _, player) in players.items()}
    fallback = scenario.get("save_morale_fallback", False)
    effective = {uid: effective_inputs(values, fallback) for uid, values in requested.items()}
    if fallback:
        for uid, player in result.items():
            if requested[uid].get("morale") is None:
                player["defaults_applied"] = {"morale": FAVORABLE_MORALE}
    counts = Counter(side for side, _, _ in players.values())
    for stage, (_, snapshot) in zip(STAGES, snapshots):
        seen = set()
        slots = set()
        for raw in snapshot["players"]:
            identity = (raw["side"], raw["native_id"])
            uid = identities.get(identity)
            slot = (raw["side"], raw["slot"])
            if (uid is None or uid in seen or slot in slots or
                    type(raw["slot"]) is not int or not 0 <= raw["slot"] < counts[raw["side"]]):
                raise ValueError(f"原生球员身份或名单位置异常，{stage} {identity}")
            fixed_order = stage == "applied" or (stage == "prepared" and not generated)
            if fixed_order and raw["slot"] != players[uid][1]:
                raise ValueError(f"原生首发或替补位置不一致，{stage} UID {uid}")
            values = {field: raw[field] for field in RAW_FIELDS}
            if any(type(value) is not int for value in values.values()):
                raise ValueError(f"原生状态值格式异常，{stage} UID {uid}")
            if schema == 4 and stage != "applied" and values["team_cohesion"] != values["team_cohesion_raw"]:
                raise ValueError(f"原生准备后的球队磨合必须直接读回，{stage} UID {uid}")
            if stage == "applied":
                for field, expected in effective[str(uid)].items():
                    if values[field] != expected:
                        raise ValueError(f"原生写入回读不一致，UID {uid} {field}: {values[field]} != {expected}")
            result[str(uid)][stage] = {"native_id": raw["native_id"], "slot": raw["slot"], **values}
            seen.add(uid)
            slots.add(slot)
        if seen != set(players):
            raise ValueError(f"原生球员状态名单不完整，{stage}")
    return {"schema": schema, "source": "original_native_player_objects", "players": result}
