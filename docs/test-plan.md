# Test plan: a test for every requirement (Output 4)

Run all: `python tools/run_tests.py` (or `python -m pytest`). Run one file: `python -m pytest tests/test_alerts.py -v`.
Take a screenshot of each passing run for your report. The fault replays (T7–T10) take a few minutes.

| ID | Requirement | What is tested | File::test |
|---|---|---|---|
| T1 | R1 | risk group from conditions and age | test_rules::test_risk_groups_follow_conditions_and_age |
| T2 | R2 | a valid reading is stored (201) | test_api::test_normal_reading_is_created |
| T3 | R3 | model beats the always-Normal baseline on Critical, on unseen patients | test_model::* |
| T4 | R4 | Critical → alert with patient ID, vitals, timestamp, assigned clinician | test_alerts::test_critical_reading_raises_alert_with_id_vitals_timestamp |
| T5 | R5 | clinician gets 403 for another clinician's patient, alerts and thresholds | test_security::* |
| T6 | R6, R8 | history in time order; chart renders | test_api::*history*, test_security::test_dashboard_chart_renders_a_png |
| T7 | R9 | dropouts, resent copies and late readings never crash the API | test_faults::test_T7_… |
| T8 | R9 | every resent copy is 200 and never creates a second alert | test_faults::test_T8_… |
| T9 | R9 | glitched readings from healthy patients raise no false alert (edge on); refused with 422 when edge is off | test_faults::test_T9_…, test_T9b_… |
| T10 | R9 | real Critical episodes are not missed | test_faults::test_T10_… |
| T11 | R10 | thresholds can be set, raise a status one level, never lower it, reject nonsense | test_alerts::*threshold* |
| T12 | R7 | no names in the register; passwords hashed | test_security::* |
| T13 | R11 | edge range check, early warning, bounded buffer, backoff never retries a 422 | test_edge::* |
| T14 | extra | drift monitoring: same data is stable, shifted data is flagged, too little data is not judged; `/model/health` needs a login | test_drift::* |
| T15 | R5 | dashboard: only my patients, most urgent first; another clinician's patient is a 403 page; no redirect to other websites | test_security::test_overview_lists_only_my_patients_most_urgent_first, test_dashboard_errors_are_pages_and_api_errors_stay_json, test_acknowledge_cannot_redirect_to_another_website |
| T16 | R9 | odd timestamps (time zone, space, date only) never cause a 500; negative history limit is clamped | test_api::test_timestamp_*, test_history_limit_* |
| T17 | R2 | live mode: readings stamped with the current minute, unique ids per hour; default replay unchanged | test_live |
| T18 | R8 | chart window is real time (1/3/6 h); missing readings and vitals are drawn as gaps, not bridged | test_charts |
| T19 | R2 R4 R9 R10 | Week 9: app 2.0 `SpO2` reaches the history as `spo2` (end to end); unknown fields are 422; glucose mmol/L converted; safety net pages; Page/Review levels; a limit change needs a reason and is audited; missing-SpO2 share; chart band and alert markers | test_week9_contract |
| T20 | R5 R7 | Week 10: JWT expiry, tampering and `alg: none` refused; log-out revokes; admin sees the access log but no patient data; a device may only send for its own patient; 5 failures pause an ID; TOTP matches RFC 6238; MFA blocks password-only log-in; own salt per account and ≥ 600,000 rounds; a changed model file is refused (503) | test_week10_security |
| T21 | extra | Week 7 and 11: p50/p95/p99 from `/metrics`; confidence stored with every reading | test_week7_11_ops |
| T22 | R7 extra | research export is k-anonymous and pseudonyms need the key; SCI arithmetic; the app 2.0 sender | test_tools |

## Evidence written by scripts (run them, then screenshot or quote the result files)
| Script | Result file | Week |
|---|---|---|
| `python tools/patient_clusters.py` | `docs/results/clusters.md`, `clusters.png` | 3 |
| `python tools/cleaning_check.py` | `docs/results/cleaning_check.md` | 4 |
| `python tools/probe_model.py` | `docs/results/model_probe.md` | 9 |
| `python tools/trust_scorecard.py` | `docs/results/trust_scorecard.md` / `.json` | 10, 11 |
| `python tools/carbon.py` | `docs/results/carbon.md` | 11 |
| `python tools/make_model_card.py` | `docs/model_card.md` | 11 |

## Not covered by automated tests (do these by hand and screenshot)
- Run the simulator with `APP_VERSION=2` and confirm SpO2 still appears on the dashboard (the Week 9 incident, replayed).
- Set `MFA_REQUIRED=on`, restart, log in with the code from `python tools/show_totp.py C01`.
- Log in as `A01`: the access log shows your clinician log-ins and the records you opened.
- `docker compose up --build`: both containers start, `/health` is 200, dashboard works.
- Stop the API container for 15 seconds mid-run and confirm the simulator recovers (Week 8 pattern).
- Log in as two clinicians in two private windows and confirm each sees only their five patients.
- Usability: can a clinician find a Critical patient in under 5 seconds?
