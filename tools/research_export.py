"""A safer data export for research (Week 10: data protection, k-anonymity).

    python tools/research_export.py [k]   (default k = 3; writes data/research_export.csv, not in Git)

A researcher wants the readings, not the people. Before anything leaves the system:
  * patient IDs are replaced by pseudonyms: HMAC(SECRET_KEY, patient_id). The same patient
    always gets the same pseudonym, but nobody without the key can work back to the ID.
  * exact ages become 10-year bands (an exact age plus conditions can identify someone)
  * conditions are kept, but every combination of (age band, conditions, risk group) must be
    shared by at least k patients. Rarer combinations are generalised (conditions -> "other"),
    and if that is still too rare the patient is left out - and the report says how many.
  * clinician IDs, reading IDs and exact timestamps are dropped; time becomes "minutes since start"
This is pseudonymisation, NOT anonymisation: under UK GDPR the export is still personal data.
"""
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd

from src import config


def pseudonym(patient_id: str, key: str) -> str:
    return "R" + hmac.new(key.encode(), patient_id.encode(), hashlib.sha256).hexdigest()[:10]


def age_band(age: int) -> str:
    low = age // 10 * 10
    return f"{low}-{low + 9}"


def k_anonymous_register(patients: list, k: int) -> tuple:
    """(register rows that are safe to release, number left out)."""
    reg = pd.DataFrame(patients)
    reg["age_band"] = reg["age"].map(age_band)
    reg["conditions"] = reg["conditions"].map(lambda c: ", ".join(sorted(c)) or "none")
    quasi = ["age_band", "conditions", "risk_group"]
    size = reg.groupby(quasi)["patient_id"].transform("count")
    reg.loc[size < k, "conditions"] = "other"                 # step 1: generalise rare combinations
    size = reg.groupby(quasi)["patient_id"].transform("count")
    keep = reg[size >= k]                                       # step 2: suppress what is still unique
    return keep, len(reg) - len(keep)


def main(k: int = 3):
    key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    patients = json.loads(config.PATIENTS_PATH.read_text())
    safe, dropped = k_anonymous_register(patients, k)
    if not config.DB_PATH.exists():
        sys.exit("No database yet: run the API and the simulator first (the export is of stored readings).")
    readings = _from_db()
    readings = readings[readings["patient_id"].isin(safe["patient_id"])].copy()
    start = pd.to_datetime(readings["timestamp"]).min()
    readings["minute"] = ((pd.to_datetime(readings["timestamp"]) - start).dt.total_seconds() // 60).astype(int)
    out = readings.merge(safe[["patient_id", "age_band", "conditions", "risk_group"]], on="patient_id")
    out["person"] = out["patient_id"].map(lambda p: pseudonym(p, key))
    out = out[["person", "minute", "age_band", "conditions", "risk_group", *config.VITALS]]
    path = ROOT / "data" / "research_export.csv"
    out.to_csv(path, index=False)
    print(f"k = {k}: {safe['patient_id'].nunique()} patients released, {dropped} left out (too rare), "
          f"{len(out)} readings -> {path.relative_to(ROOT)}")


def _from_db() -> pd.DataFrame:
    import sqlite3
    with sqlite3.connect(str(config.DB_PATH)) as conn:
        df = pd.read_sql_query("SELECT patient_id, ts AS timestamp, heart_rate, spo2, systolic, diastolic, "
                               "temperature, glucose FROM readings", conn)
    return df


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
