# Output 3 · Ethics, security, privacy, sustainability, societal

**The argued paragraphs are yours.** Column 2 states honestly what this build does, so you do not claim more
than exists. Column 3 holds prompts for your critical discussion.

## Security (R5)
| Topic | What this build does | What you must argue |
|---|---|---|
| Access control | Every patient route checks the patient is assigned to the logged-in clinician (403 otherwise); tested | Is 403 vs 404 the right choice? (enumeration) |
| Authentication | PBKDF2 (1,000,000 rounds, own salt per account); JWT (HS256) valid 15 minutes, revoked on log-out; ID paused 15 min after 5 failures; optional TOTP MFA (`MFA_REQUIRED`); session cookie (HttpOnly, SameSite=Lax) | Lockout vs MFA: which first, and why? (see `docs/threat-model.md`) |
| Roles | clinician / device / admin; admin reads the access log but no vital signs | Is least privilege enough without a real identity provider (NHS CIS2)? |
| Device auth | A key per device, HMAC(DEVICE_KEY, patient ID); a device can only send for its own patient | Certificates (mTLS)? Key rotation when a phone is lost? |
| Accountability | Access log (log-ins, failed log-ins, records opened, refusals); limit changes need a reason and are audited | Who reviews the logs, and how often? |
| Model integrity | SHA-256 of the model file checked before loading; mismatch = 503 | Signing the model, not just fingerprinting it |
| Web attacks | CSRF token on every dashboard form; Jinja auto-escaping; parameterised SQL | Threat model (STRIDE or similar): list threats, who, impact, mitigation, residual risk |
| Secrets | In `.env` (git-ignored), never in code | Secret rotation, vaults |
| Containers | Slim base image, non-root user | Image scanning, pinned digests |
| **Not implemented** | TLS, encryption at rest, rate limiting per IP, append-only logs, MFA on by default | Say so, and say what you would add first |

## Privacy and data protection (R7)
| Topic | What this build does | What you must argue |
|---|---|---|
| No real data | 100 % simulated; tested that the register has no names | Why this satisfies R7 for the prototype |
| UK GDPR | Nothing personal exists, but the *design* stores health data | Special category data, lawful basis, data minimisation, retention, DPIA, right of access/erasure: how would a real deployment comply? (cite ICO guidance) |
| Minimisation | Stores only the vitals needed; the always-on demo deletes readings after 7 days, the access log after 30 | Do you need to keep every reading forever? |
| DPIA | Facts filled in `docs/dpia.md` | Lawful basis, necessity, risks, sign-off: *yours* |
| Research use | `tools/research_export.py`: HMAC pseudonyms, age bands, k-anonymity (k = 3) | Pseudonymised data is still personal data (ICO): what else is needed? |

## Ethics and responsible AI
| Topic | Evidence in the build | Prompts |
|---|---|---|
| Alarm fatigue | One alert per episode, repeat counter, escalation | Too few alerts is dangerous; too many is ignored: where is your line? |
| False negatives | Recall for Critical, T10 | Who is harmed by a missed Critical? |
| Transparency | Each alert lists the vitals that drove it; each reading shows how sure the model was; `docs/model_card.md` | Is a rule-based explanation honest for a forest model? (see assumption A3) |
| Fairness | Recall for Critical by group (diabetes, risk group) on the dashboard; `docs/results/trust_scorecard.md` | Non-diabetic and low-risk patients are below the target: what would you do? Pulse oximeters and skin tone? |
| Blind spots | `tools/probe_model.py`: the model under-calls one abnormal vital on its own; safety-net rules always page | Rules + model (hybrid): who is accountable for which part? |
| Human in the loop | Model advises; clinician acknowledges; "the model is unsure" shown below 70 % | Automation bias |
| Label limitation | Labels made by a rule (A3) | What does this do to every performance claim you make? |

## Sustainability
| Topic | Evidence | Prompts |
|---|---|---|
| Compute per request | Notebook 03 timing table (model loaded once vs every request) | Cost and carbon of per-request waste |
| Edge filtering | Impossible values blanked before sending | What does the edge save in network traffic? Measure it. |
| Image size | Simulator image needs numpy only; API image carries scikit-learn, pandas, matplotlib | Run `docker images` and record the sizes |
| Carbon | SCI per patient-day in `docs/results/carbon.md` (about 15 g CO2e, almost all from keeping a server on) | Are the assumptions fair? What would change the number most? |
| Retraining | Not scheduled | Carbon-aware retraining (GB Carbon Intensity API) |

## Regulation (Week 11) — *your argument*
UK GDPR and the Data Protection Act 2018 (health data is special category); MHRA rules for software as a medical
device (would this count?); DCB0129 / DCB0160 clinical safety standards; the EU AI Act (high-risk if used in care);
the Algorithmic Transparency Recording Standard (ATRS) for public-sector algorithms.

## Societal
Digital exclusion, clinician workload, trust, over-reliance, who owns the data, effect on patient autonomy and
on health inequalities. *Your argument, with sources.*
