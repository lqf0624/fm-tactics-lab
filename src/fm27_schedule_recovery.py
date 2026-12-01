"""Coruna career calibration. Gaps in training are kickoff-to-kickoff hours."""
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def models():
    return json.loads(Path(__file__).with_name("fm27_recovery_models.json").read_bytes())


def predict(model, uid, initial, minutes, hours):
    predicted = {}
    if initial.get("condition") is not None:
        curve = model["condition"]
        deficit = 10000-initial["condition"]+curve["cost_per_90"][0]*minutes/90
        predicted["condition"] = max(0,min(10000,round(10000-deficit*2**(-hours/curve["half_life"]))))
    if initial.get("fatigue_raw") is not None:
        value = signed(initial["fatigue_raw"])
        base,carry,load,recovery = model["fatigue"]
        pooled = max(-32768,min(32767,round(base+carry*value+load*minutes/90+recovery*hours/24)))
        personal = round(pooled+model["offset"].get(str(uid),0))
        predicted["fatigue_raw"] = max(-32768,min(32767,personal)) % 65536
    return predicted


def signed(raw):
    return raw if raw<32768 else raw-65536
