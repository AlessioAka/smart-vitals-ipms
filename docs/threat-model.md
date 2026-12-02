# Threat model (STRIDE, Week 10)

What is being protected: patients' vital signs and alerts (health data, UK GDPR special category), the
correctness of alerts (a silenced or faked alert can hurt someone), and the clinicians' accounts.

Trust boundaries: phone → API (internet), browser → dashboard (internet), API → SQLite file and model file (server disk).

Columns 1–3 describe what the build actually does (checked by the tests in `tests/test_week10_security.py`,
`tests/test_security.py` and `tests/test_week9_contract.py`). **Likelihood, impact and the residual-risk
argument are yours to judge and justify.**

| STRIDE | Threat in this system | What the build does about it | Likelihood / impact | Residual risk and what next |
|---|---|---|---|---|
| **S**poofing | Someone logs in as a clinician with a guessed or leaked password | PBKDF2 (1,000,000 rounds, own salt per account); ID paused for 15 min after 5 failures; optional 6-digit TOTP code (`MFA_REQUIRED=on`); same message for wrong ID and wrong password | *YOUR TURN* | *YOUR TURN (e.g. why MFA is off in the demo, and what that costs)* |
| **S**poofing | A fake device sends readings for a patient | Every device has its own key, HMAC(DEVICE_KEY, patient ID); a device may only send for its own patient (403) | *YOUR TURN* | *Keys are still shared secrets in `.env`; certificates (mTLS)?* |
| **T**ampering | Readings or tokens changed in transit | Tokens are HS256-signed JWTs (a changed claim breaks the signature; `alg: none` refused). **No TLS** in the prototype | *YOUR TURN* | *YOUR TURN: TLS is the first thing to add before any real network* |
| **T**ampering | The model file is swapped for a poisoned one (a pickle runs code when loaded) | SHA-256 fingerprint checked before `joblib.load`; mismatch = not loaded, `/health` 503 | *YOUR TURN* | *The fingerprint sits next to the model: an attacker who can write both wins. Signing?* |
| **T**ampering | A clinician quietly widens a patient's limits so alerts stop | Limits can only RAISE a status; every change needs a reason and is audited (who, when, old → new, why) | *YOUR TURN* | *YOUR TURN* |
| **R**epudiation | "I never opened that record" / "I never changed that limit" | Access log (logins, failed logins, records opened, refusals) and the limit audit trail, both with UTC times | *YOUR TURN* | *Logs are in the same database an admin can edit: append-only storage?* |
| **I**nformation disclosure | A clinician reads another clinician's patient (OWASP API1) | Object-level check on every patient route (403), tested; admin role sees no vital signs | *YOUR TURN* | *403 vs 404 reveals which IDs exist (see `docs/api.md`)* |
| **I**nformation disclosure | Secrets leak through Git or the Docker image | `.env` is git-ignored and docker-ignored; secrets come from the environment | *YOUR TURN* | *Rotation, a secrets manager* |
| **I**nformation disclosure | Research export identifies a patient | `tools/research_export.py`: HMAC pseudonyms, 10-year age bands, k-anonymity (k = 3) with generalisation and suppression | *YOUR TURN* | *Pseudonymised data is still personal data (ICO)* |
| **D**enial of service | Flood of readings or log-in attempts | Strict validation, bounded edge buffer, backoff with jitter on the device side; per-ID pause on log-in | *YOUR TURN* | *No rate limit per IP; Flask dev server; the lockout itself can be abused to lock a clinician out* |
| **E**levation of privilege | A clinician or device calls admin routes, or edits a token's role | Roles checked on every route (clinician / device / admin); role is inside the signed token | *YOUR TURN* | *YOUR TURN* |

## Lockout vs MFA (the Week 10 trade-off, in one line each)
- Locking an account for good after N failures stops guessing, but lets anyone lock a nurse out of the ward's alerts.
- This build pauses one ID for 15 minutes, and attempts during the pause do not extend it.
- MFA protects the account even when the password leaks, but adds friction at 3 a.m. on a busy shift.
- *YOUR TURN: which would you turn on first for a real trust, and why?*
