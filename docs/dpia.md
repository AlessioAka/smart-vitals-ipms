# Data protection impact assessment (DPIA), draft for a real deployment (Week 10)

The prototype holds **no real personal data** (R7). A DPIA is about the design: what would happen if MedLink
Community Health Trust ran it with real patients. UK GDPR Article 35 requires one for large-scale processing of
health data. Use the ICO's DPIA template headings; the facts below come from the code, the judgements are yours.

## 1. What is processed (facts from the build)

| Data | Where | Why it is needed | Kept for |
|---|---|---|---|
| Patient ID, age, conditions, risk group, diabetes yes/no | `patients` table | assign a clinician; risk group and diabetes are model features | as long as the patient is monitored |
| Vital signs every minute (HR, SpO2, BP, temperature, glucose) with time | `readings` table | classify, show trends, alert (R2, R3, R6) | 7 days in the always-on demo (`deploy/supervisor.py`); *YOUR TURN for real use* |
| Model status, how sure it was, reasons, action level | `readings` table | explain each status to the clinician | same as readings |
| Alerts (patient, clinician, vitals, time, acknowledged) | `alerts` table | R4 and escalation | 7 days in the demo |
| Clinician ID, password hash, role, MFA secret | `clinicians` table | log-in, least privilege | while the account exists |
| Who opened which record, failed log-ins | `access_log` table | accountability, spotting misuse | 30 days in the demo |
| Limit changes with reasons | `limit_audit` table | accountability for clinical decisions | *YOUR TURN* |

No names, addresses, NHS numbers or dates of birth are stored. Ages are whole years.

## 2. Data flow
Phone (edge check, buffer) → `POST /readings` (device key) → API (validate, classify) → SQLite → dashboard (clinician
log-in, own patients only). Research use only through `tools/research_export.py` (pseudonymised, k-anonymous).

## 3. Lawful basis — *YOUR TURN*
Article 6 basis (public task for an NHS trust?) and Article 9 condition for health data (9(2)(h), health care?).
Cite the ICO guidance you used.

## 4. Necessity and proportionality — *YOUR TURN*
Is one reading a minute needed, or would every 5 minutes do? Is age needed, or an age band? Is 7 days enough?

## 5. Risks to individuals — *YOUR TURN* (likelihood × severity)
Prompts: a missed Critical (physical harm); a false alarm at night (distress); another clinician reading records;
a leaked research export; pulse oximeters reading high on darker skin (unequal harm); patients without a smartphone
or signal (digital exclusion).

## 6. Measures already in the build
Object-level access checks; roles with least privilege; per-device keys; salted PBKDF2; 15-minute tokens with
revocation; optional MFA; access log and limit audit; strict input contract; model fingerprint; retention clean-up;
pseudonymised, k-anonymous research export; no secrets in Git.

## 7. Measures still needed — *YOUR TURN*
For example TLS, encryption at rest, a real identity provider (NHS CIS2), backups, a retention policy agreed with
the Caldicott Guardian, a clinical safety case (DCB0129 / DCB0160), and testing on real devices across skin tones.

## 8. Sign-off — *YOUR TURN*
Who would approve this (DPO, Caldicott Guardian, clinical safety officer)?
