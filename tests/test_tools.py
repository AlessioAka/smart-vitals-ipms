"""T22 · The Week 3-11 tools: k-anonymous research export, carbon arithmetic, the app 2.0 sender."""
import json
import sys
from pathlib import Path

from simulator.run_simulator import as_app2
from src import config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import carbon  # noqa: E402
import research_export as rx  # noqa: E402


def test_every_released_group_has_at_least_k_patients():
    patients = json.loads(config.PATIENTS_PATH.read_text())
    for k in (2, 3, 5):
        safe, dropped = rx.k_anonymous_register(patients, k)
        sizes = safe.groupby(["age_band", "conditions", "risk_group"]).size()
        assert (sizes >= k).all() and len(safe) + dropped == len(patients)


def test_pseudonyms_are_stable_but_need_the_key():
    assert rx.pseudonym("P001", "k1") == rx.pseudonym("P001", "k1")
    assert rx.pseudonym("P001", "k1") != rx.pseudonym("P001", "k2")
    assert "P001" not in rx.pseudonym("P001", "k1") and rx.age_band(67) == "60-69"


def test_sci_adds_operational_and_embodied_carbon():
    r = carbon.sci(0.03)
    assert abs(r["sci_g"] - (r["operational_g"] + r["embodied_g"])) < 1e-9
    assert 0 < r["model_g"] < r["operational_g"]     # the model's own arithmetic is the small part


def test_app2_sender_matches_what_the_adapter_expects():
    r = as_app2({"reading_id": "x", "patient_id": "P001", "spo2": 95.0, "glucose": 180})
    assert r["SpO2"] == 95.0 and "spo2" not in r and r["glucose"] == 10.0 and r["glucose_unit"] == "mmol/L"
