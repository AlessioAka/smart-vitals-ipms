"""SQLite storage: patients, readings, alerts, thresholds (R5, R6), plus the
Week 9-10 additions: the audit trail of limit changes, the access log and
revoked tokens.

SQLite is in Python's standard library, so there is nothing extra to install,
and the file lives in a Docker volume so history survives a restart (Week 8).
The API keeps NO readings in memory (stateless, Week 7), so every copy of the
API sees the same history.
"""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import current_app, g

from werkzeug.security import check_password_hash, generate_password_hash

from app import totp

ADMIN_ID = "A01"  # the one admin account: reads the access log, never sees vital signs (Week 10)

SCHEMA = """
CREATE TABLE IF NOT EXISTS clinicians (
    clinician_id TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'clinician',     -- clinician | admin (devices have keys, not accounts)
    mfa_secret TEXT                             -- shared secret for 6-digit codes (app/totp.py)
);
CREATE TABLE IF NOT EXISTS patients (
    patient_id TEXT PRIMARY KEY,
    clinician_id TEXT NOT NULL REFERENCES clinicians(clinician_id),
    age INTEGER, conditions TEXT, risk_group TEXT, has_diabetes INTEGER
);
CREATE TABLE IF NOT EXISTS thresholds (
    patient_id TEXT PRIMARY KEY REFERENCES patients(patient_id),
    values_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS readings (
    reading_id TEXT PRIMARY KEY,           -- UNIQUE: the safety net for resent copies
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    ts TEXT NOT NULL,
    heart_rate REAL, spo2 REAL, systolic REAL, diastolic REAL, temperature REAL, glucose REAL,
    status TEXT NOT NULL,
    reasons TEXT,
    late INTEGER NOT NULL DEFAULT 0,
    level TEXT,                            -- page | review | none (Week 9 hybrid alerting)
    confidence REAL                        -- how sure the model was of its label (Week 11)
);
CREATE INDEX IF NOT EXISTS idx_readings_patient_ts ON readings(patient_id, ts);
CREATE TABLE IF NOT EXISTS alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id TEXT NOT NULL REFERENCES patients(patient_id),
    clinician_id TEXT NOT NULL,
    reading_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    last_ts TEXT NOT NULL,
    status TEXT NOT NULL,
    vitals TEXT NOT NULL,
    reasons TEXT,
    repeat_count INTEGER NOT NULL DEFAULT 1,
    acknowledged INTEGER NOT NULL DEFAULT 0
);
-- Week 9: who changed a patient's limits, when, from what to what, and WHY.
CREATE TABLE IF NOT EXISTS limit_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id TEXT NOT NULL,
    clinician_id TEXT NOT NULL,
    at TEXT NOT NULL,                      -- real UTC time of the change
    field TEXT NOT NULL,
    old_value REAL,
    new_value REAL,
    reason TEXT NOT NULL
);
-- Week 10: who looked at what (and every failed log-in). Never stores vital signs.
CREATE TABLE IF NOT EXISTS access_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    who TEXT,
    action TEXT NOT NULL,
    target TEXT,
    outcome TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_access_who_at ON access_log(who, at);
-- Week 10: tokens handed back on log-out stop working before their 15 minutes are up.
CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    expires INTEGER NOT NULL
);
"""

VITAL_COLUMNS = ["heart_rate", "spo2", "systolic", "diastolic", "temperature", "glucose"]

# Columns added after the first version. A database made before them gets them added
# (ALTER TABLE) on start-up, so the always-on demo keeps its history.
_LATER_COLUMNS = [
    ("clinicians", "role", "TEXT NOT NULL DEFAULT 'clinician'"),
    ("clinicians", "mfa_secret", "TEXT"),
    ("readings", "level", "TEXT"),
    ("readings", "confidence", "REAL"),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def connect(path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_conn() -> sqlite3.Connection:
    """One database connection per request (closed in app.main's teardown)."""
    if "conn" not in g:
        g.conn = connect(current_app.config["DB_PATH"])
    return g.conn


def hash_password(password: str, rounds: int) -> str:
    """PBKDF2-SHA256 with `rounds` iterations and a fresh random salt EVERY time it is called.

    Week 10: OWASP asks for at least 600,000 rounds; the app uses 1,000,000 (PASSWORD_ROUNDS).
    Each account gets its own salt, so two people with the same password still get
    different hashes, and one cracked hash says nothing about the others.
    """
    return generate_password_hash(password, method=f"pbkdf2:sha256:{rounds}")


def _migrate(conn) -> None:
    for table, column, decl in _LATER_COLUMNS:
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}  # names from the list above
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def init_db(conn: sqlite3.Connection, patients: list, demo_password: str, rounds: int = 1_000_000) -> None:
    # Every query in this file uses "?" placeholders, never string formatting: values are sent
    # separately from the SQL, which makes SQL injection impossible.
    """Create tables and load the patient register. Passwords are stored HASHED."""
    conn.executescript(SCHEMA)
    _migrate(conn)
    if conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0:
        for cid in sorted({p["clinician_id"] for p in patients}):
            conn.execute("INSERT OR IGNORE INTO clinicians (clinician_id, password_hash, role, mfa_secret) "
                         "VALUES (?, ?, 'clinician', ?)", (cid, hash_password(demo_password, rounds),
                                                           totp.new_secret()))
        for p in patients:
            conn.execute(
                "INSERT INTO patients VALUES (?,?,?,?,?,?)",
                (p["patient_id"], p["clinician_id"], p["age"], json.dumps(p["conditions"]),
                 p["risk_group"], int(p["has_diabetes"])),
            )
    if get_account(conn, ADMIN_ID) is None:
        conn.execute("INSERT INTO clinicians (clinician_id, password_hash, role, mfa_secret) VALUES (?, ?, 'admin', ?)",
                     (ADMIN_ID, hash_password(demo_password, rounds), totp.new_secret()))
    # Every account must: use DEMO_PASSWORD (if .env changed, the old password stops working),
    # have the current number of rounds, and have its OWN salt (older databases shared one hash).
    seen = set()
    for row in conn.execute("SELECT clinician_id, password_hash, mfa_secret FROM clinicians").fetchall():
        h = row["password_hash"]
        if (h in seen or not h.startswith(f"pbkdf2:sha256:{rounds}$")
                or not check_password_hash(h, demo_password)):
            h = hash_password(demo_password, rounds)
            conn.execute("UPDATE clinicians SET password_hash = ? WHERE clinician_id = ?", (h, row["clinician_id"]))
        seen.add(h)
        if not row["mfa_secret"]:
            conn.execute("UPDATE clinicians SET mfa_secret = ? WHERE clinician_id = ?",
                         (totp.new_secret(), row["clinician_id"]))
    conn.commit()


# ---------------------------------------------------------------- accounts
def get_account(conn, account_id: str):
    return conn.execute("SELECT * FROM clinicians WHERE clinician_id = ?", (account_id,)).fetchone()


def log_access(conn, who, action: str, target, outcome: str) -> None:
    """One line in the access log (Week 10). The caller commits."""
    conn.execute("INSERT INTO access_log (at, who, action, target, outcome) VALUES (?,?,?,?,?)",
                 (utc_now(), who, action, target, outcome))


def recent_failures(conn, account_id: str, minutes: int) -> int:
    since = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    return conn.execute("SELECT COUNT(*) FROM access_log WHERE who = ? AND action = 'login' "
                        "AND outcome LIKE 'failed: wrong%' AND at >= ?", (account_id, since)).fetchone()[0]


def access_log(conn, limit: int = 200) -> list:
    return [dict(r) for r in conn.execute("SELECT * FROM access_log ORDER BY log_id DESC LIMIT ?", (limit,))]


def revoke(conn, jti: str, expires: int) -> None:
    now = int(datetime.now(timezone.utc).timestamp())
    conn.execute("DELETE FROM revoked_tokens WHERE expires < ?", (now,))  # expired ones need no list
    conn.execute("INSERT OR IGNORE INTO revoked_tokens VALUES (?, ?)", (jti, expires))
    conn.commit()


def is_revoked(conn, jti: str) -> bool:
    return conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone() is not None


# ---------------------------------------------------------------- patients
def get_patient(conn, patient_id):
    return conn.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,)).fetchone()


def patients_of(conn, clinician_id):
    return conn.execute("SELECT * FROM patients WHERE clinician_id = ? ORDER BY patient_id",
                        (clinician_id,)).fetchall()


def get_thresholds(conn, patient_id) -> dict:
    row = conn.execute("SELECT values_json FROM thresholds WHERE patient_id = ?", (patient_id,)).fetchone()
    return json.loads(row["values_json"]) if row else {}


def set_thresholds(conn, patient_id, values: dict, clinician_id: str = "", reason: str = "") -> dict:
    """Save the new limits and, in the same transaction, one audit line per limit that CHANGED."""
    old = get_thresholds(conn, patient_id)
    merged = {k: v for k, v in {**old, **values}.items() if v is not None}
    at = utc_now()
    for field in sorted(set(old) | set(merged)):
        if old.get(field) != merged.get(field):
            conn.execute("INSERT INTO limit_audit (patient_id, clinician_id, at, field, old_value, new_value, reason) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (patient_id, clinician_id, at, field, old.get(field), merged.get(field), reason))
    conn.execute("INSERT OR REPLACE INTO thresholds VALUES (?, ?)", (patient_id, json.dumps(merged)))
    conn.commit()
    return merged


def limit_history(conn, patient_id: str, limit: int = 50) -> list:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM limit_audit WHERE patient_id = ? ORDER BY audit_id DESC LIMIT ?", (patient_id, limit))]


# ---------------------------------------------------------------- readings
def already_stored(conn, reading_id: str) -> bool:
    """Idempotency (Week 8): have we seen this reading_id before?"""
    return conn.execute("SELECT 1 FROM readings WHERE reading_id = ?", (reading_id,)).fetchone() is not None


def latest_ts(conn, patient_id):
    row = conn.execute("SELECT MAX(ts) AS t FROM readings WHERE patient_id = ?", (patient_id,)).fetchone()
    return row["t"]


def last_reading(conn, patient_id: str):
    """The patient's newest reading (by measurement time), or None."""
    row = conn.execute("SELECT * FROM readings WHERE patient_id = ? ORDER BY ts DESC LIMIT 1",
                       (patient_id,)).fetchone()
    return dict(row) if row else None


def recent_all(conn, n: int) -> list:
    """The newest n readings from ALL patients (vitals only): input for drift monitoring."""
    rows = conn.execute("SELECT heart_rate, spo2, systolic, diastolic, temperature, glucose "
                        "FROM readings ORDER BY ts DESC LIMIT ?", (n,)).fetchall()
    return [dict(r) for r in rows]


def newest_ts(conn):
    """The newest reading from ANY patient: the system's "now" on the simulated clock."""
    return conn.execute("SELECT MAX(ts) AS t FROM readings").fetchone()["t"]


def recent_readings(conn, patient_id: str, before_ts: str, n: int) -> list:
    """The last n readings measured before `before_ts`, oldest first."""
    rows = conn.execute(
        "SELECT * FROM readings WHERE patient_id = ? AND ts < ? ORDER BY ts DESC LIMIT ?",
        (patient_id, before_ts, n)).fetchall()
    return [dict(r) for r in reversed(rows)]


def store_reading(conn, reading: dict, status: str, reasons: list, late: bool,
                  level: str | None = None, confidence: float | None = None) -> None:
    conn.execute(
        "INSERT INTO readings (reading_id, patient_id, ts, heart_rate, spo2, systolic, diastolic, "
        "temperature, glucose, status, reasons, late, level, confidence) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (reading["reading_id"], reading["patient_id"], reading["timestamp"],
         *[reading.get(v) for v in VITAL_COLUMNS], status, json.dumps(reasons), int(late), level, confidence))


def missing_share(conn, patient_id: str, vital: str, n: int = 60):
    """Share of the patient's last n readings with no value for `vital` (Week 9: silence is a signal).
    None if there are no readings. `vital` always comes from VITAL_COLUMNS, never from a request."""
    if vital not in VITAL_COLUMNS:
        raise ValueError(vital)
    row = conn.execute(f"SELECT COUNT(*) AS n, SUM({vital} IS NULL) AS gaps FROM "
                       "(SELECT * FROM readings WHERE patient_id = ? ORDER BY ts DESC LIMIT ?)",
                       (patient_id, n)).fetchone()
    return (row["gaps"] or 0) / row["n"] if row["n"] else None


def history(conn, patient_id: str, limit: int = 120) -> list:
    rows = conn.execute(
        "SELECT * FROM (SELECT * FROM readings WHERE patient_id = ? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
        (patient_id, limit)).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ alerts
def open_alert(conn, patient_id: str):
    """The patient's newest alert that nobody has acknowledged yet."""
    return conn.execute(
        "SELECT * FROM alerts WHERE patient_id = ? AND acknowledged = 0 ORDER BY ts DESC LIMIT 1",
        (patient_id,)).fetchone()


def add_alert(conn, alert: dict) -> int:
    cur = conn.execute(
        "INSERT INTO alerts (patient_id, clinician_id, reading_id, ts, last_ts, status, vitals, reasons) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (alert["patient_id"], alert["clinician_id"], alert["reading_id"], alert["timestamp"],
         alert["timestamp"], alert["status"], json.dumps(alert["vitals"]), json.dumps(alert["reasons"])))
    return cur.lastrowid


def bump_alert(conn, alert_id: int, ts: str) -> None:
    conn.execute("UPDATE alerts SET repeat_count = repeat_count + 1, last_ts = MAX(last_ts, ?) "
                 "WHERE alert_id = ?", (ts, alert_id))


def alerts_for_patient(conn, patient_id: str) -> list:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM alerts WHERE patient_id = ? ORDER BY ts DESC", (patient_id,)).fetchall()]


def alerts_for_clinician(conn, clinician_id: str) -> list:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM alerts WHERE clinician_id = ? ORDER BY ts DESC", (clinician_id,)).fetchall()]


def get_alert(conn, alert_id: int):
    return conn.execute("SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone()


def acknowledge(conn, alert_id: int) -> None:
    conn.execute("UPDATE alerts SET acknowledged = 1 WHERE alert_id = ?", (alert_id,))
    conn.commit()
