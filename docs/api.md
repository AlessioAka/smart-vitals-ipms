# API contract (Week 8: the API is a contract)

Base URL `http://localhost:8000`. All bodies are JSON. Change this file whenever the API changes.

| Method and path | Who | Does | Success | Errors | Brief |
|---|---|---|---|---|---|
| `POST /readings` | device (`X-Device-Id` + `X-Device-Key`) | adapt, validate, check device, recognise copies, classify, store, alert | **201** new · **200** copy | 401 · 403 · 404 · 422 · 503 | R2 R4 R6 R9 |
| `POST /login` | anyone | ID + password (+ `code` if MFA is on) → token for **15 minutes** | 200 | 401 · 429 | R5 |
| `POST /logout` | clinician, admin | revoke this token now | 200 | 401 | R5 |
| `GET /patients` | clinician | only **my** patients | 200 | 401 · 403 | R5 |
| `GET /patients/{id}/readings?limit=` | clinician | history in time order (late readings included); `limit` 1–1000, default 120 | 200 | 401 · 403 · 404 | R6 R5 |
| `GET /patients/{id}/alerts` | clinician | alert history for a patient | 200 | 401 · 403 · 404 | R6 |
| `GET /patients/{id}/thresholds` | clinician | my limits for this patient | 200 | 401 · 403 · 404 | R10 |
| `PUT /patients/{id}/thresholds` | clinician | set / clear limits (`null` clears); **`reason` required** | 200 | 401 · 403 · 404 · 422 | R10 |
| `GET /patients/{id}/limit-history` | clinician | who changed which limit, when, from what to what, and why | 200 | 401 · 403 · 404 | R10 |
| `GET /alerts[?clinician=ME]` | clinician | my alerts, with `escalated` flag | 200 | 401 · 403 | R4 |
| `POST /alerts/{id}/acknowledge` | clinician | acknowledge an alert | 200 | 401 · 403 · 404 | R4 |
| `GET /model/health` | clinician | serving model, fingerprint, test recall for Critical (overall and by group), drift per vital | 200 | 401 · 403 | extra |
| `GET /metrics` | clinician, admin | p50 / p95 / p99 milliseconds per reading, readings per patient per minute, outcomes | 200 | 401 | Week 7 |
| `GET /access-log?limit=` | **admin** | who opened which record, failed log-ins, refusals | 200 | 401 · 403 | Week 10 |
| `GET /health` | Docker | alive and model loaded (and its fingerprint matched)? | 200 | 503 | R11 |

Dashboard pages (browser, cookie session + CSRF token): `/dashboard/login`, `/dashboard`,
`/dashboard/patients/{id}`, `/dashboard/patients/{id}/chart.png`, `/dashboard/access-log` (admin).

## Roles (least privilege, Week 10)

| Role | Proves who it is with | May |
|---|---|---|
| device | `X-Device-Id: P001` + its own `X-Device-Key` | send readings for **its own patient only** (else 403) |
| clinician | ID + password (+ 6-digit code if `MFA_REQUIRED=on`) | read and manage **their own** patients only |
| admin (`A01`) | ID + password (+ code) | read the access log and `/metrics`; **no** vital signs (403) |

A device's key is `HMAC-SHA256(DEVICE_KEY, device id)`, first 32 hex characters (`src/devicekeys.py`).
Print one with `python -m src.devicekeys P001`. One stolen phone can no longer send for every patient.

## POST /readings

```json
{"reading_id": "P001-0042", "patient_id": "P001", "timestamp": "2026-01-01T08:42:00",
 "heart_rate": 72, "spo2": 97.5, "systolic": 121, "diastolic": 77, "temperature": 36.7, "glucose": 130}
```
`glucose` only for patients with diabetes. Any vital may be `null`/missing, but at least one must be present.
Allowed ranges: heart_rate 30–220, spo2 50–100, systolic 50–260, diastolic 30–150, temperature 30–43, glucose 20–600.
`timestamp` must be a string with a date **and** a time (ISO 8601). It is stored in one standard form,
`2026-01-01T08:42:00`: a time zone (`+01:00`, `Z`) is converted to UTC; a date on its own is a 422.

**The contract is strict (Week 9).** Any field not listed above is a 422 (`unknown field 'heartrate'`),
instead of being quietly ignored. Before that check, an adapter translates what the phone app 2.0 is known
to send: `SpO2` becomes `spo2`, and `"glucose_unit": "mmol/L"` converts glucose to mg/dL (× 18).
Sending both `SpO2` and `spo2`, or another unit, is a 422.

| Reply | When | Body |
|---|---|---|
| 201 | new reading stored | `{"outcome":"created","reading_id":"P001-0042","status":"Normal","level":"none","confidence":0.97,"alert":false,"alert_id":null,"suppressed":false,"late":false,"reasons":[],"adapted":[]}` |
| 200 | same `reading_id` seen before | `{"outcome":"duplicate","reading_id":"P001-0042"}` |
| 422 | a rule is broken | `{"outcome":"invalid","reading_id":"P001-0042","problems":["heart_rate = 250 is outside 30 to 220"]}` |
| 403 | device sends for another patient | `{"outcome":"forbidden","message":"device P001 may only send readings for P001"}` |
| 404 | no such patient | `{"outcome":"unknown patient"}` |
| 401 | wrong / missing device ID or key | `{"outcome":"unauthorised",...}` |
| 503 | no model loaded | `{"outcome":"no model loaded"}` |

Order of checks: device key (401) → adapt + shape (422) → device's own patient (403) → patient exists (404)
→ already stored (200) → classify, limits, safety net, store (201).

`level` (Week 9, hybrid system): **page** = Critical, an alert is raised and escalates if not acknowledged;
**review** = Warning, look at the patient on the next round; **none**. A few values always page whatever the
model says (the safety net): SpO2 < 88, systolic < 90, glucose < 70.
`confidence` (Week 11) is the share of the forest's trees that voted for the status; under 0.7 the dashboard
says the model is unsure. Every reply carries the `reading_id`, and the API log has one line per reading with
it, so one reading can be traced from the phone to the database.

**Why a copy is 200, not 201:** nothing new was created; a retry must be safe (idempotency key = `reading_id`).
**Why a missing SpO2 is still 201:** refusing it would lose the other vitals (R9). The pipeline fills short gaps,
and the dashboard flags a patient when half of the last hour has no SpO2 ("silence is a signal").
**Late readings** (measured more than 15 min before the newest stored reading) are stored and classified,
marked `late: true`, but do not page the clinician (the moment has passed). See `docs/assumptions.md` A9.

## POST /login

```json
{"clinician_id": "C01", "password": "...", "code": "123456"}
```
`code` only when `MFA_REQUIRED=on` (6-digit TOTP, RFC 6238; demo: `python tools/show_totp.py C01`).
Reply: `{"outcome":"ok","token":"<JWT>","role":"clinician","expires_in":900}`. The token is a JWT signed with
HS256 (`app/tokens.py`): claims `sub`, `role`, `iat`, `exp`, `jti`. After 5 wrong passwords in 15 minutes an
ID is paused for 15 minutes (429); attempts during the pause do not extend it.

## PUT /patients/{id}/thresholds

```json
{"heart_rate_high": 110, "spo2_low": 90, "reason": "COPD: usual SpO2 90-92 %, agreed with respiratory team"}
```
Every limit that changes is written to the audit trail with who, when (UTC), old value, new value and the reason.

## Security notes
- 403 (not 404) for another clinician's patient follows the Week 8 contract; it reveals that the ID exists.
  Discuss that trade-off in your threat model (`docs/threat-model.md`).
- No password or key is in the code: `DEVICE_KEY`, `SECRET_KEY`, `DEMO_PASSWORD`, `MFA_REQUIRED` come from `.env`
  (read by `src/config.py`; a real environment variable wins). Changing `DEMO_PASSWORD` takes effect at the next start.
- Passwords: PBKDF2-SHA256, 1,000,000 rounds, a separate random salt per account.
- The model file's SHA-256 is checked against `models/smart_vitals_model.json` before loading; a mismatch means
  no model is loaded and `/health` is 503 (`model file fingerprint does not match`).
- Run directly, the API listens on `127.0.0.1` only. The Docker image sets `HOST=0.0.0.0`.
