"""The Smart Vitals API (Week 8). Run:  python -m app.main

Contract (see docs/api.md):
  POST /readings                    device       201 new | 200 copy | 401 | 403 | 404 | 422
  POST /login                       -            200 token | 401 | 429
  POST /logout                      any user     200 (the token stops working at once)
  GET  /patients                    clinician    only MY patients
  GET  /patients/<id>/readings      clinician    200 | 403 | 404
  GET  /patients/<id>/alerts        clinician    200 | 403 | 404
  GET  /patients/<id>/thresholds    clinician    200 | 403 | 404
  PUT  /patients/<id>/thresholds    clinician    200 | 403 | 404 | 422   (a "reason" is required)
  GET  /patients/<id>/limit-history clinician    who changed which limit, when and why
  GET  /alerts                      clinician    my alerts (?clinician=ME only)
  POST /alerts/<id>/acknowledge     clinician    200 | 403 | 404
  GET  /model/health                clinician    model name, test metrics, subgroups, drift per vital
  GET  /metrics                     clinician, admin   p50/p95/p99 time to handle a reading (Week 7)
  GET  /access-log                  admin        who looked at what (Week 10)
  GET  /health                      -            200 | 503
Plus the dashboard pages (dashboard/views.py).
"""
import json
import logging
import math
import os
import sqlite3
import time
from collections import Counter, deque

from flask import Flask, g, jsonify, request

from app import alerts as A, auth, contract, db, validation
from app.db import get_conn
from app.classify import classify
from src import config, drift, model as M, rules

log = logging.getLogger("smart_vitals")


def _on(name: str, default: str = "off") -> bool:
    return os.environ.get(name, default).lower() in ("on", "1", "true", "yes")


def default_config() -> dict:
    """Settings come from the environment (.env locally, env_file in Docker), never from the code."""
    return {
        "DB_PATH": str(config.DB_PATH),
        "MODEL_PATH": str(config.MODEL_PATH),
        "PATIENTS_PATH": str(config.PATIENTS_PATH),
        "DRIFT_REFERENCE_PATH": str(config.DRIFT_REFERENCE_PATH),
        "DEVICE_KEY": os.environ.get("DEVICE_KEY", "dev-device-key"),
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev-secret-change-me"),
        "DEMO_PASSWORD": os.environ.get("DEMO_PASSWORD", "demo-only-change-me"),
        "MFA_REQUIRED": _on("MFA_REQUIRED"),
        "PASSWORD_ROUNDS": 1_000_000,   # PBKDF2 rounds (OWASP: at least 600,000)
        "TOKEN_MINUTES": auth.TOKEN_MINUTES,
    }


def percentile(values: list, p: float):
    """The value below which p % of the values fall (nearest-rank method). None if empty."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)], 2)


def create_app(overrides: dict | None = None) -> Flask:
    """App factory: tests build an app with a temporary database and their own model."""
    app = Flask(__name__, template_folder=str(config.ROOT / "dashboard" / "templates"),
                static_folder=None)
    app.config.update(default_config())
    app.config.update(overrides or {})
    # Session cookie: not readable by page scripts (HttpOnly), not sent by other sites' forms (SameSite).
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    app.config["MODEL_PROBLEM"] = None

    # Load the model ONCE at start-up, not on every request (Week 8 design C vs D:
    # notebook 03 measures loading per request as about 3x slower).
    app.config["MODEL"] = app.config.get("MODEL")
    if app.config["MODEL"] is None:
        try:
            app.config["MODEL"] = M.load_model(app.config["MODEL_PATH"])
        except FileNotFoundError:
            app.config["MODEL_PROBLEM"] = "model file not found"
            log.error("model file not found: %s", app.config["MODEL_PATH"])  # /health then says 503
        except M.ModelIntegrityError as err:
            # Week 10: a model file that does not match its fingerprint is never loaded.
            app.config["MODEL_PROBLEM"] = "model file fingerprint does not match"
            log.error("REFUSED to load the model: %s", err)
    # What the training data looked like, for drift monitoring (extra feature; src/drift.py).
    if "DRIFT_REFERENCE" not in app.config:
        from pathlib import Path
        app.config["DRIFT_REFERENCE"] = drift.load_reference(Path(app.config["DRIFT_REFERENCE_PATH"]))

    # Week 7: how long each reading takes to handle, kept in memory for /metrics (newest 5,000).
    app.config["LATENCY"] = deque(maxlen=5000)   # (wall-clock time, milliseconds)
    app.config["OUTCOMES"] = Counter()

    # Create the tables and load the patient register on first start (R1, R5).
    with open(app.config["PATIENTS_PATH"], encoding="utf-8") as f:
        patients = json.load(f)
    conn = db.connect(app.config["DB_PATH"])
    db.init_db(conn, patients, app.config["DEMO_PASSWORD"], app.config["PASSWORD_ROUNDS"])
    conn.close()
    weak = validation.password_problems(app.config["DEMO_PASSWORD"])
    if weak:
        log.warning("DEMO_PASSWORD is weak: %s", "; ".join(weak))

    @app.teardown_appcontext
    def close_conn(_exc):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    # ------------------------------------------------------------- helpers
    def own_patient(patient_id, action="read"):
        """(patient, error_response). 404 if it does not exist, 403 if it is not mine (R5).

        This is the object-level check (OWASP API1: broken object-level authorisation):
        being logged in is not enough, the patient must be assigned to THIS clinician.
        Every answer, allowed or not, goes in the access log (Week 10).
        """
        conn = get_conn()
        patient = db.get_patient(conn, patient_id)
        if patient is None:
            return None, (jsonify({"outcome": "unknown patient"}), 404)
        if patient["clinician_id"] != g.clinician_id:
            db.log_access(conn, g.clinician_id, action, patient_id, "refused: not your patient")
            conn.commit()
            return None, (jsonify({"outcome": "forbidden", "message": "not your patient"}), 403)
        db.log_access(conn, g.clinician_id, action, patient_id, "ok")
        conn.commit()
        return patient, None

    # ------------------------------------------------------------- health
    @app.get("/health")
    def health():
        """Docker's health check: 200 only when the model is loaded (docker-compose waits for it)."""
        if app.config["MODEL"] is None:
            return jsonify({"status": app.config["MODEL_PROBLEM"] or "no model loaded"}), 503
        return jsonify({"status": "ok"}), 200

    # ----------------------------------------------------------- ingest
    @app.post("/readings")
    @auth.device_key_required
    def post_reading():
        started = time.perf_counter()
        response = _post_reading()
        ms = (time.perf_counter() - started) * 1000
        app.config["LATENCY"].append((time.time(), ms))
        body = response[0].get_json(silent=True) or {}
        app.config["OUTCOMES"][body.get("outcome", "?")] += 1
        # Observability (Week 9): one line per reading, findable by its reading_id.
        log.info("reading %s from %s -> %s %s %s (%.1f ms)", body.get("reading_id", "-"), g.device_id,
                 response[1], body.get("outcome"), body.get("level", ""), ms)
        return response

    def _post_reading():
        """One reading from a device. The heart of the system (R2, R3, R4, R6, R9, R10)."""
        # 1. ADAPT, then VALIDATE against the contract (Week 9). Anything broken is the caller's fault:
        #    422 with every problem listed, including fields the contract does not know.
        payload, notes, problems = contract.adapt(request.get_json(silent=True))
        problems += contract.unknown_fields(payload) + validation.problems_in(payload)
        rid = payload.get("reading_id") if isinstance(payload, dict) else None
        if problems:
            return jsonify({"outcome": "invalid", "reading_id": rid, "problems": problems}), \
                validation.status_code("invalid")

        # From here on the timestamp is always in one standard form (see validation.clean_timestamp).
        payload = {**payload, "timestamp": validation.clean_timestamp(payload["timestamp"])}

        # 2. THIS DEVICE'S PATIENT? A device may only send for the patient it belongs to (Week 10).
        if payload["patient_id"] != g.device_id:
            return jsonify({"outcome": "forbidden", "reading_id": rid,
                            "message": f"device {g.device_id} may only send readings for {g.device_id}"}), \
                validation.status_code("forbidden")
        # 3. KNOWN PATIENT? 404 if not.
        conn = get_conn()
        patient = db.get_patient(conn, payload["patient_id"])
        if patient is None:
            return jsonify({"outcome": "unknown patient", "reading_id": rid}), validation.status_code("unknown patient")
        # 4. RESENT COPY? (idempotency, Week 7/8) The same reading_id again is a success (200),
        #    but nothing new is stored and no second alert is raised (R9).
        if db.already_stored(conn, rid):
            return jsonify({"outcome": "duplicate", "reading_id": rid}), validation.status_code("duplicate")
        if app.config["MODEL"] is None:
            return jsonify({"outcome": "no model loaded", "reading_id": rid}), 503

        # 5. LATE? Measured long before the newest reading we hold: store it, but do not page anyone (A9).
        ts = payload["timestamp"]
        late = A.is_late(ts, db.latest_ts(conn, patient["patient_id"]))

        # 6. CLASSIFY with the trained model, using the patient's recent history for trend features (R3).
        history_rows = db.recent_readings(conn, patient["patient_id"], ts, config.HISTORY_WINDOW)
        status, vitals, confidence = classify(app.config["MODEL"], patient, history_rows, payload)

        # 7. THRESHOLDS: the clinician's own limits for this patient (R10; can only raise the status),
        #    then the SAFETY NET (Week 9): a few values always page, whatever the model said.
        status, breaches = A.apply_thresholds(status, vitals, db.get_thresholds(conn, patient["patient_id"]))
        net = A.safety_net(vitals)
        if net:
            status = "Critical"
        level = A.alert_level(status)
        reasons = rules.explain(vitals) + breaches + net   # "why": which vitals drove the status

        # 8. STORE the reading as it arrived (validated), never the cleaned copy (raw data is kept) (R6).
        try:
            db.store_reading(conn, payload, status, reasons, late, level, confidence)
        except sqlite3.IntegrityError:
            # Two copies arrived at the same moment and the other one was stored first.
            # The UNIQUE reading_id is the safety net: answer "duplicate", not a 500.
            conn.rollback()
            return jsonify({"outcome": "duplicate", "reading_id": rid}), validation.status_code("duplicate")

        # 9. ALERT the assigned clinician on Critical (R4), at most once per episode (alarm-fatigue control):
        #    a repeat Critical soon after an unacknowledged alert only raises that alert's repeat counter.
        alert_id, new_alert, suppressed = None, False, False
        if status == "Critical" and not late:
            open_alert = db.open_alert(conn, patient["patient_id"])
            if open_alert is not None and A.within_cooldown(ts, open_alert["last_ts"]):
                db.bump_alert(conn, open_alert["alert_id"], ts)
                alert_id, suppressed = open_alert["alert_id"], True
            else:
                alert = A.make_alert(patient, rid, ts, status, vitals, reasons)
                alert_id = db.add_alert(conn, alert)
                new_alert = True
                log.warning("ALERT to %s: patient %s %s at %s %s", alert["clinician_id"],
                            alert["patient_id"], alert["status"], ts, alert["vitals"])
        conn.commit()  # reading and alert are saved together, or not at all
        return jsonify({"outcome": "created", "reading_id": rid, "status": status, "level": level,
                        "confidence": confidence, "alert": new_alert, "alert_id": alert_id,
                        "suppressed": suppressed, "late": late, "reasons": reasons,
                        "adapted": notes}), validation.status_code("created")

    # -------------------------------------------------------------- login
    @app.post("/login")
    def login():
        """ID + password (+ 6-digit code if MFA_REQUIRED) in, a 15-minute token out (R5, Week 10)."""
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {}
        cid, password = str(body.get("clinician_id", "")), str(body.get("password", ""))
        conn = get_conn()
        row, outcome = auth.check_login(conn, cid, password, str(body.get("code", "")))
        db.log_access(conn, cid or None, "login", "api", auth.LOG_TEXT[outcome])
        conn.commit()
        if outcome == "locked":
            return jsonify({"outcome": "locked", "message": f"too many failed log-ins: wait "
                                                            f"{auth.LOCKOUT_MINUTES} minutes"}), 429
        if outcome == "code needed":
            return jsonify({"outcome": "unauthorised", "message": "6-digit code missing or wrong"}), 401
        if row is None:
            return jsonify({"outcome": "unauthorised", "message": "wrong ID or password"}), 401
        return jsonify({"outcome": "ok", "token": auth.issue_token(cid, row["role"]), "role": row["role"],
                        "expires_in": app.config["TOKEN_MINUTES"] * 60}), 200

    @app.post("/logout")
    @auth.role_required("clinician", "admin")
    def logout():
        """Revoke this token now, instead of waiting for it to expire (Week 10)."""
        if g.user.get("jti"):
            db.revoke(get_conn(), g.user["jti"], g.user["exp"])
        db.log_access(get_conn(), g.user["id"], "logout", "api", "ok")
        get_conn().commit()
        return jsonify({"outcome": "logged out"}), 200

    # ----------------------------------------------------------- patients
    @app.get("/patients")
    @auth.clinician_required
    def my_patients():
        rows = db.patients_of(get_conn(), g.clinician_id)   # the SQL filters by the logged-in clinician
        return jsonify([{k: r[k] for k in ("patient_id", "age", "risk_group", "has_diabetes")}
                        | {"conditions": json.loads(r["conditions"])} for r in rows]), 200

    @app.get("/patients/<patient_id>/readings")
    @auth.clinician_required
    def patient_readings(patient_id):
        patient, error = own_patient(patient_id, "read readings")
        if error:
            return error
        # Between 1 and 1000. (A negative LIMIT means "no limit" in SQLite, so it must be clamped.)
        limit = max(1, min(request.args.get("limit", default=120, type=int), 1000))
        return jsonify(db.history(get_conn(), patient["patient_id"], limit)), 200

    @app.get("/patients/<patient_id>/alerts")
    @auth.clinician_required
    def patient_alerts(patient_id):
        patient, error = own_patient(patient_id, "read alerts")
        if error:
            return error
        return jsonify(db.alerts_for_patient(get_conn(), patient["patient_id"])), 200

    @app.get("/patients/<patient_id>/thresholds")
    @auth.clinician_required
    def get_thresholds(patient_id):
        patient, error = own_patient(patient_id, "read limits")
        if error:
            return error
        return jsonify(db.get_thresholds(get_conn(), patient["patient_id"])), 200

    @app.put("/patients/<patient_id>/thresholds")
    @auth.clinician_required
    def put_thresholds(patient_id):
        """Change limits. Week 9: every change needs a reason, and is kept in the audit trail."""
        patient, error = own_patient(patient_id, "change limits")
        if error:
            return error
        body = request.get_json(silent=True)
        reason = body.pop("reason", None) if isinstance(body, dict) else None
        problems = validation.threshold_problems(body) + validation.reason_problems(reason)
        if problems:
            return jsonify({"outcome": "invalid", "problems": problems}), 422
        return jsonify(db.set_thresholds(get_conn(), patient["patient_id"], body, g.clinician_id,
                                         reason.strip())), 200

    @app.get("/patients/<patient_id>/limit-history")
    @auth.clinician_required
    def limit_history(patient_id):
        patient, error = own_patient(patient_id, "read limit history")
        if error:
            return error
        return jsonify(db.limit_history(get_conn(), patient["patient_id"])), 200

    # ------------------------------------------------------------- alerts
    @app.get("/alerts")
    @auth.clinician_required
    def my_alerts():
        asked = request.args.get("clinician")
        if asked and asked != g.clinician_id:
            return jsonify({"outcome": "forbidden", "message": "not your alerts"}), 403
        conn = get_conn()
        rows = db.alerts_for_clinician(conn, g.clinician_id)
        now = db.newest_ts(conn)
        for r in rows:
            r["escalated"] = A.is_escalated(r, now)
        return jsonify(rows), 200

    @app.post("/alerts/<int:alert_id>/acknowledge")
    @auth.clinician_required
    def acknowledge(alert_id):
        row = db.get_alert(get_conn(), alert_id)
        if row is None:
            return jsonify({"outcome": "unknown alert"}), 404
        if row["clinician_id"] != g.clinician_id:
            return jsonify({"outcome": "forbidden", "message": "not your alert"}), 403
        db.acknowledge(get_conn(), alert_id)
        return jsonify({"outcome": "acknowledged", "alert_id": alert_id}), 200

    # ------------------------------------------------------- model health
    @app.get("/model/health")
    @auth.clinician_required
    def model_health():
        """Which model is serving, how it scored on unseen patients, and whether live data drifts."""
        from dashboard.views import model_health as health_report
        report = health_report(get_conn())
        report.pop("units", None)
        return jsonify(report), 200

    # ------------------------------------------------- metrics (Week 7)
    @app.get("/metrics")
    @auth.role_required("clinician", "admin")
    def metrics():
        return jsonify(metrics_report()), 200

    def metrics_report() -> dict:
        """Time to handle a reading: the median, and the slow tail (p95, p99) that users actually feel."""
        samples = list(app.config["LATENCY"])
        ms = [m for _, m in samples]
        last_minute = sum(1 for t, _ in samples if t >= time.time() - 60)
        n_patients = get_conn().execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        return {
            "readings_measured": len(ms),
            "p50_ms": percentile(ms, 50), "p95_ms": percentile(ms, 95), "p99_ms": percentile(ms, 99),
            "readings_last_minute": last_minute,
            "readings_per_patient_per_minute": round(last_minute / n_patients, 2) if n_patients else None,
            "outcomes": dict(app.config["OUTCOMES"]),
        }

    app.config["METRICS_REPORT"] = metrics_report

    # --------------------------------------------- access log (Week 10)
    @app.get("/access-log")
    @auth.role_required("admin")
    def access_log():
        limit = max(1, min(request.args.get("limit", default=200, type=int), 1000))
        return jsonify(db.access_log(get_conn(), limit)), 200

    # ---------------------------------------------------------- dashboard
    from dashboard.views import bp as dashboard_bp
    app.register_blueprint(dashboard_bp)

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Only this computer can reach the API unless HOST says otherwise (the Dockerfile sets
    # HOST=0.0.0.0, which a container needs so that its published port works).
    # load_dotenv=False: src/config.py has already read .env, so Flask need not look for python-dotenv.
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 8000)),
                     load_dotenv=False)
