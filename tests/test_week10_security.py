"""T20 · Week 10: JWT tokens, revocation, roles (least privilege), per-device keys, lockout,
MFA codes (RFC 6238), password storage, the access log and the model fingerprint."""
import base64
import json
import shutil
import tempfile
import time
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash

from app import db, tokens, totp, validation
from app.main import create_app, default_config
from src import config, model as M
from tests.helpers import (PASSWORD, auth, device_headers, make_client, normal_reading, post, small_model,
                           token)

SECRET = "test-secret"


# ----- JWT
def test_jwt_round_trip_and_claims():
    t = tokens.make({"sub": "C01", "role": "clinician"}, SECRET, minutes=15, now=1000)
    claims = tokens.read(t, SECRET, now=1001)
    assert claims["sub"] == "C01" and claims["exp"] == 1000 + 15 * 60 and claims["jti"]


def test_jwt_expired_tampered_wrong_key_and_alg_none_are_refused():
    t = tokens.make({"sub": "C01", "role": "clinician"}, SECRET, minutes=15, now=1000)
    with pytest.raises(tokens.TokenError, match="expired"):
        tokens.read(t, SECRET, now=1000 + 15 * 60)
    with pytest.raises(tokens.TokenError):
        tokens.read(t, "another-secret", now=1001)
    header, claims, sig = t.split(".")
    as_admin = base64.urlsafe_b64encode(json.dumps({**tokens.read(t, SECRET, now=1001), "role": "admin"})
                                        .encode()).rstrip(b"=").decode()
    with pytest.raises(tokens.TokenError, match="signature"):
        tokens.read(f"{header}.{as_admin}.{sig}", SECRET, now=1001)
    none_header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    with pytest.raises(tokens.TokenError, match="HS256"):
        tokens.read(f"{none_header}.{claims}.", SECRET, now=1001)


def test_login_token_lasts_15_minutes():
    c = make_client()
    body = c.post("/login", json={"clinician_id": "C01", "password": PASSWORD}).get_json()
    assert body["expires_in"] == 15 * 60 and body["role"] == "clinician"


def test_logout_revokes_the_token_at_once():
    c = make_client()
    h = auth(c)
    assert c.get("/patients", headers=h).status_code == 200
    assert c.post("/logout", headers=h).status_code == 200
    assert c.get("/patients", headers=h).status_code == 401


# ----- roles
def test_admin_reads_the_access_log_but_no_patient_data():
    c = make_client()
    h = auth(c, "A01")
    assert c.get("/access-log", headers=h).status_code == 200
    for path in ("/patients", "/patients/P001/readings", "/alerts", "/model/health"):
        assert c.get(path, headers=h).status_code == 403, path


def test_clinician_cannot_read_the_access_log():
    c = make_client()
    assert c.get("/access-log", headers=auth(c)).status_code == 403


def test_access_log_records_reads_refusals_and_failed_logins():
    c = make_client()
    c.get("/patients/P001/readings", headers=auth(c))
    c.get("/patients/P001/readings", headers=auth(c, "C02"))
    c.post("/login", json={"clinician_id": "C03", "password": "wrong"})
    log = c.get("/access-log", headers=auth(c, "A01")).get_json()
    outcomes = {(r["who"], r["action"], r["outcome"]) for r in log}
    assert ("C01", "read readings", "ok") in outcomes
    assert ("C02", "read readings", "refused: not your patient") in outcomes
    assert ("C03", "login", "failed: wrong ID or password") in outcomes
    assert not any("heart_rate" in json.dumps(r) for r in log)   # no vital signs in the log


def test_admin_dashboard_goes_to_the_access_log():
    from tests.test_security import _login_page
    c = make_client()
    csrf = _login_page(c)
    r = c.post("/dashboard/login", data={"csrf": csrf, "clinician_id": "A01", "password": PASSWORD})
    assert r.headers["Location"].endswith("/dashboard/access-log")
    assert c.get("/dashboard").status_code == 302                 # the patient overview is not for admins
    assert "Access log" in c.get("/dashboard/access-log").get_data(as_text=True)


# ----- devices
def test_device_may_only_send_for_its_own_patient():
    c = make_client()
    assert post(c, normal_reading("P002", 1), device="P001").status_code == 403
    assert post(c, normal_reading("P002", 1)).status_code == 201


def test_device_key_of_another_device_is_401():
    c = make_client()
    stolen = device_headers("P002")["X-Device-Key"]
    r = c.post("/readings", json=normal_reading(), headers={"X-Device-Id": "P001", "X-Device-Key": stolen})
    assert r.status_code == 401
    assert c.post("/readings", json=normal_reading(), headers={"X-Device-Key": stolen}).status_code == 401


# ----- log-in: lockout and MFA
def test_five_failures_pause_the_id_but_not_other_ids():
    c = make_client()
    for _ in range(5):
        c.post("/login", json={"clinician_id": "C02", "password": "guess"})
    assert c.post("/login", json={"clinician_id": "C02", "password": PASSWORD}).status_code == 429
    assert token(c, "C01") is not None


def test_totp_matches_the_rfc_6238_test_vector():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.totp(secret, at=59) == "287082"            # RFC 6238 appendix B (last 6 of 94287082)
    assert totp.verify(secret, "287082", at=59 + 30)       # one step of clock drift is allowed
    assert not totp.verify(secret, "287082", at=59 + 120)


def test_with_mfa_on_a_password_alone_is_not_enough():
    c = make_client()
    c.application.config["MFA_REQUIRED"] = True
    assert c.post("/login", json={"clinician_id": "C01", "password": PASSWORD}).status_code == 401
    with c.application.app_context():
        secret = db.get_account(db.get_conn(), "C01")["mfa_secret"]
    r = c.post("/login", json={"clinician_id": "C01", "password": PASSWORD, "code": totp.totp(secret)})
    assert r.status_code == 200


# ----- password storage
def test_real_setting_is_at_least_600k_pbkdf2_rounds():
    assert default_config()["PASSWORD_ROUNDS"] >= 600_000


def test_every_account_has_its_own_salt():
    c = make_client()
    with c.application.app_context():
        hashes = [r["password_hash"] for r in db.get_conn().execute("SELECT password_hash FROM clinicians")]
    assert len(hashes) == len(set(hashes)) >= 5
    assert all(h.startswith("pbkdf2:sha256:1000$") and check_password_hash(h, PASSWORD) for h in hashes)


def test_password_policy():
    assert validation.password_problems("smartvitalshealth") == []
    assert validation.password_problems("password123")          # common and short
    assert validation.password_problems("aaaaaaaaaaaaaa")       # one character repeated


# ----- model file fingerprint
def test_a_changed_model_file_is_refused_and_health_is_503():
    tmp = Path(tempfile.mkdtemp())
    shutil.copy(config.MODEL_PATH, tmp / "m.joblib")
    shutil.copy(config.MODEL_PATH.with_suffix(".json"), tmp / "m.json")
    M.check_fingerprint(tmp / "m.joblib")                     # the untouched copy passes
    with open(tmp / "m.joblib", "ab") as f:
        f.write(b"tampered")
    with pytest.raises(M.ModelIntegrityError):
        M.check_fingerprint(tmp / "m.joblib")
    (tmp / "patients.json").write_text(config.PATIENTS_PATH.read_text())
    app = create_app({"DB_PATH": str(tmp / "t.db"), "PATIENTS_PATH": str(tmp / "patients.json"),
                      "MODEL_PATH": str(tmp / "m.joblib"), "PASSWORD_ROUNDS": 1000})
    r = app.test_client().get("/health")
    assert r.status_code == 503 and "fingerprint" in r.get_json()["status"]


def test_tokens_use_real_time_not_simulated_time():
    t = tokens.make({"sub": "C01"}, SECRET, minutes=15)
    assert tokens.read(t, SECRET)["exp"] > time.time()


def test_small_model_still_loads():   # the fingerprint check does not break normal loading
    assert small_model() is not None
