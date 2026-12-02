"""The reading contract, and an adapter for the phone app's version 2.0 (Week 9).

Week 9's story: the phone app was updated, and overnight it started sending
    {"SpO2": 86.7, "glucose": 5.1, "glucose_unit": "mmol/L"}
instead of
    {"spo2": 86.7, "glucose": 92}
The old API ignored the unknown "SpO2" key, so every oxygen reading became "missing"
and nobody noticed - the dashboard just showed dashes. Silence looked like calm.

Two fixes, in this order:
  1. adapt()          translate what we KNOW about (app 2.0's renamed field and its unit)
  2. unknown_fields() then refuse anything that is still not in the contract (422),
                      so the next surprise is loud instead of silent.
"""
from src import config

CONTRACT_FIELDS = {"reading_id", "patient_id", "timestamp", *config.VITALS}

RENAMED = {"SpO2": "spo2"}        # app 2.0 name -> contract name
MMOL_TO_MG_DL = 18                # glucose: 1 mmol/L is about 18 mg/dL


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def adapt(payload):
    """Return (payload in contract form, notes about what was changed, problems)."""
    if not isinstance(payload, dict):
        return payload, [], []
    out, notes, problems = dict(payload), [], []
    for old, new in RENAMED.items():
        if old in out:
            if out.get(new) is not None:
                problems.append(f"both {old} and {new} were sent: send one")
                continue
            out[new] = out.pop(old)
            notes.append(f"{old} renamed to {new}")
    if "glucose_unit" in out:
        unit = out.pop("glucose_unit")
        if unit == "mmol/L":
            if _number(out.get("glucose")):
                out["glucose"] = round(out["glucose"] * MMOL_TO_MG_DL)
                notes.append("glucose converted from mmol/L to mg/dL")
        elif unit != "mg/dL":
            problems.append(f"glucose_unit = {unit!r}: use mg/dL or mmol/L")
    return out, notes, problems


def unknown_fields(payload) -> list:
    """Strict contract: name every field we do not know, instead of quietly dropping it."""
    if not isinstance(payload, dict):
        return []
    return [f"unknown field {k!r} (not in the reading contract, see docs/api.md)"
            for k in sorted(payload, key=str) if k not in CONTRACT_FIELDS]
