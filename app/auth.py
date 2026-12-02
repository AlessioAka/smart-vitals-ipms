"""Who is calling, and what may they do? (R5, Week 10)

Three kinds of caller, each allowed only what it needs (least privilege):

  role        how it proves who it is                       may
  ----------  --------------------------------------------  ---------------------------------------
  device      X-Device-Id + its own X-Device-Key            send readings for ITS patient only
  clinician   ID + password (+ 6-digit code if MFA is on)   see and manage ITS OWN patients only
  admin       ID + password (+ code)                        read the access log; never vital signs

A logged-in API caller holds a JWT (app/tokens.py) that lasts TOKEN_MINUTES and can
be revoked on log-out. The dashboard uses a signed session cookie instead.
Passwords are stored as salted PBKDF2 hashes (app/db.py). Keys and secrets come
from the environment (.env), never from the code.
"""
import hmac
import logging
from functools import wraps

from flask import abort, current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from app import db, tokens, totp
from src import devicekeys

log = logging.getLogger("smart_vitals")

TOKEN_MINUTES = 15                 # Week 10: short-lived tokens; log in again after 15 minutes
LOCKOUT_FAILURES = 5               # this many failed log-ins for one ID ...
LOCKOUT_MINUTES = 15               # ... within this many minutes pauses that ID (see check_login)
_DUMMY_HASH = None                 # used when the ID does not exist (see check_login)

# How each log-in outcome is written in the access log. Only "failed: wrong ..." lines count towards
# the pause, so attempts made DURING a pause do not keep extending it.
LOG_TEXT = {"ok": "ok", "failed": "failed: wrong ID or password", "code needed": "failed: wrong or missing code",
            "locked": "refused: ID paused after failed log-ins"}


def issue_token(account_id: str, role: str) -> str:
    return tokens.make({"sub": account_id, "role": role}, current_app.config["SECRET_KEY"],
                       current_app.config.get("TOKEN_MINUTES", TOKEN_MINUTES))


def check_login(conn, account_id: str, password: str, code: str = "") -> tuple:
    """(account row or None, outcome). Outcome is ok | failed | locked | code needed.

    * Same answer whether the ID or the password was wrong, so nobody can learn which IDs exist.
      A wrong ID still costs one hash check, so the reply time does not give it away either.
    * Lockout vs MFA (Week 10 trade-off): locking an account for good would let an attacker lock
      a whole ward out by typing wrong passwords. Instead an ID is PAUSED for LOCKOUT_MINUTES
      after LOCKOUT_FAILURES failures, and MFA (if on) protects the account even if the password leaks.
    """
    global _DUMMY_HASH
    if db.recent_failures(conn, account_id, LOCKOUT_MINUTES) >= LOCKOUT_FAILURES:
        return None, "locked"
    row = db.get_account(conn, account_id)
    if row is None:
        _DUMMY_HASH = _DUMMY_HASH or db.hash_password("x", current_app.config["PASSWORD_ROUNDS"])
        check_password_hash(_DUMMY_HASH, password)
        return None, "failed"
    if not check_password_hash(row["password_hash"], password):
        return None, "failed"
    if current_app.config.get("MFA_REQUIRED") and not totp.verify(row["mfa_secret"], str(code or "").strip()):
        return None, "code needed"
    return row, "ok"


def _user_from_request():
    """{"id", "role"} from a Bearer token or the dashboard session, or None."""
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        try:
            claims = tokens.read(header[7:], current_app.config["SECRET_KEY"])
        except tokens.TokenError as err:
            log.info("token refused: %s", err)
            return None
        if db.is_revoked(db.get_conn(), claims.get("jti", "")):
            return None
        return {"id": claims.get("sub"), "role": claims.get("role"), "jti": claims.get("jti"),
                "exp": claims.get("exp")}
    if session.get("clinician_id"):
        return {"id": session["clinician_id"], "role": session.get("role", "clinician")}
    return None


def role_required(*roles, page=False):
    """API routes: 401 if not logged in, 403 if logged in with the wrong role.
    Dashboard pages (page=True): redirect to the log-in page, or a 403 page."""
    def decorate(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if page:  # pages use only the session cookie; a token in a header does not open them
                user = ({"id": session["clinician_id"], "role": session.get("role", "clinician")}
                        if session.get("clinician_id") else None)
            else:
                user = _user_from_request()
            if not user:
                if page:
                    return redirect(url_for("dashboard.login"))
                return jsonify({"outcome": "unauthorised", "message": "log in first"}), 401
            if user["role"] not in roles:
                if page:
                    if user["role"] == "admin":
                        return redirect(url_for("dashboard.access_log_page"))
                    abort(403)
                return jsonify({"outcome": "forbidden", "message": f"a {user['role']} may not do this"}), 403
            g.user = user
            g.clinician_id = user["id"]
            return view(*args, **kwargs)
        return wrapper
    return decorate


clinician_required = role_required("clinician")
clinician_page = role_required("clinician", page=True)


def device_key_required(view):
    """A device names itself (X-Device-Id) and proves it with its own key (X-Device-Key)."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        device = request.headers.get("X-Device-Id", "")
        sent = request.headers.get("X-Device-Key", "")
        expected = devicekeys.key_for(current_app.config["DEVICE_KEY"], device) if device else ""
        # compare_digest takes the same time whether the first or the last character differs,
        # so the key cannot be guessed one character at a time by timing the answers.
        if not device or not hmac.compare_digest(sent.encode(), expected.encode()):
            return jsonify({"outcome": "unauthorised",
                            "message": "bad or missing device key (send X-Device-Id and X-Device-Key)"}), 401
        g.device_id = device
        return view(*args, **kwargs)
    return wrapper
