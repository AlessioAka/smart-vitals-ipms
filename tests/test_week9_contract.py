"""T19 · Week 9: the reading contract, the app 2.0 adapter, hybrid alert levels, the safety net,
reasons and an audit trail for limit changes, and "silence is a signal"."""
from app import alerts as A, contract
from dashboard.charts import own_ranges, patient_chart
from tests.helpers import WHY, auth, critical_reading, make_client, normal_reading, post


def app2_reading(minute=0, **extra):
    """What the phone app 2.0 sends: "SpO2" (capital letters) and glucose in mmol/L."""
    r = normal_reading(minute=minute)
    r.pop("spo2")
    return r | {"SpO2": 97.5, "glucose": 6.0, "glucose_unit": "mmol/L"} | extra


# ----- the adapter and the strict contract
def test_adapter_renames_spo2_and_converts_mmol_to_mg_dl():
    out, notes, problems = contract.adapt({"SpO2": 86.7, "glucose": 5.0, "glucose_unit": "mmol/L"})
    assert out == {"spo2": 86.7, "glucose": 90} and problems == [] and len(notes) == 2


def test_end_to_end_app2_spo2_reaches_the_history():
    """The Week 9 bug: SpO2 sent as "SpO2" was silently dropped. Now it must arrive as spo2."""
    c = make_client()
    r = post(c, app2_reading(minute=1, SpO2=86.7))
    assert r.status_code == 201 and "SpO2 renamed to spo2" in r.get_json()["adapted"]
    stored = c.get("/patients/P001/readings", headers=auth(c)).get_json()[-1]
    assert stored["spo2"] == 86.7 and stored["glucose"] == 108   # 6.0 mmol/L x 18


def test_unknown_field_is_refused_not_ignored():
    r = post(make_client(), normal_reading(heartrate=80))
    assert r.status_code == 422
    assert any("unknown field 'heartrate'" in p for p in r.get_json()["problems"])


def test_both_old_and_new_name_or_a_strange_unit_is_422():
    c = make_client()
    assert post(c, normal_reading(SpO2=96)).status_code == 422                     # spo2 AND SpO2
    assert post(c, normal_reading(minute=1, glucose_unit="mg/dl!")).status_code == 422


def test_every_reply_carries_the_reading_id_for_tracing():
    c = make_client()
    assert post(c, normal_reading(minute=2)).get_json()["reading_id"] == "P001-0002"
    assert post(c, normal_reading(minute=3, banana=1)).get_json()["reading_id"] == "P001-0003"


# ----- hybrid system: levels and the safety net
def test_levels_follow_the_status():
    assert [A.alert_level(s) for s in ("Critical", "Warning", "Normal")] == ["page", "review", "none"]


def test_safety_net_lines():
    assert A.safety_net({"spo2": 87.9, "systolic": 120, "glucose": 100})
    assert A.safety_net({"glucose": 65}) and A.safety_net({"systolic": 85})
    assert A.safety_net({"spo2": 88, "systolic": 90, "glucose": 70, "heart_rate": None}) == []


def test_safety_net_pages_even_if_everything_else_looks_fine():
    """A healthy-looking reading with glucose 60 (hypoglycaemia) must page."""
    c = make_client()
    r = post(c, normal_reading(minute=1, glucose=60)).get_json()
    assert r["status"] == "Critical" and r["level"] == "page" and r["alert"] is True
    assert any("safety net" in s for s in r["reasons"])


def test_normal_reading_needs_no_action():
    r = post(make_client(), normal_reading(minute=1)).get_json()
    assert r["level"] == "none" and 0 < r["confidence"] <= 1


# ----- limits need a reason and are audited
def test_limit_change_without_a_reason_is_422():
    c = make_client()
    r = c.put("/patients/P001/thresholds", json={"heart_rate_high": 95}, headers=auth(c))
    assert r.status_code == 422 and "reason is required" in r.get_json()["problems"][0]


def test_limit_changes_are_kept_with_who_when_and_why():
    c = make_client()
    c.put("/patients/P001/thresholds", json={"heart_rate_high": 95, "reason": WHY}, headers=auth(c))
    c.put("/patients/P001/thresholds", json={"heart_rate_high": 100, "reason": "settled after fluids"},
          headers=auth(c))
    trail = c.get("/patients/P001/limit-history", headers=auth(c)).get_json()
    assert [(t["old_value"], t["new_value"], t["reason"]) for t in trail] == \
        [(95, 100, "settled after fluids"), (None, 95, WHY)]
    assert trail[0]["clinician_id"] == "C01" and trail[0]["at"]


def test_another_clinicians_limit_history_is_403():
    c = make_client()
    assert c.get("/patients/P001/limit-history", headers=auth(c, "C02")).status_code == 403


# ----- silence is a signal; the chart shows the patient's own range and the alerts
def test_missing_spo2_share_is_measured():
    from app import db
    c = make_client()
    for m in range(4):
        post(c, normal_reading(minute=m, spo2=None if m % 2 else 97))
    with c.application.app_context():
        assert db.missing_share(db.get_conn(), "P001", "spo2") == 0.5


def test_chart_draws_band_and_alert_markers():
    assert own_ranges({"heart_rate_low": 50, "heart_rate_high": 95, "spo2_low": 90}) == {"heart_rate": (50, 95)}
    readings = [{"ts": f"2026-01-01T08:0{m}:00", "status": "Normal", "heart_rate": 70, "spo2": 97,
                 "systolic": 120, "diastolic": 80, "temperature": 36.8, "glucose": None} for m in range(5)]
    png = patient_chart(readings, {"heart_rate_low": 50, "heart_rate_high": 95}, False,
                        alert_times=["2026-01-01T08:02:00"])
    assert png[:4] == b"\x89PNG"


def test_patient_page_shows_how_sure_and_the_audit_trail():
    from tests.test_security import _login_page
    from tests.helpers import PASSWORD
    c = make_client()
    post(c, critical_reading(minute=1))
    c.put("/patients/P001/thresholds", json={"heart_rate_high": 95, "reason": WHY}, headers=auth(c))
    csrf = _login_page(c)
    c.post("/dashboard/login", data={"csrf": csrf, "clinician_id": "C01", "password": PASSWORD})
    page = c.get("/dashboard/patients/P001").get_data(as_text=True)
    assert "How sure the model is" in page and WHY in page and "Page" in page
