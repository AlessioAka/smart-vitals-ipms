# START HERE

## What is already built (and tested here)
- Simulator with on-purpose faults, edge node, cleaning pipeline, model comparison, API, clinician login and
  access control, per-patient thresholds, alerts with escalation, dashboard with trend charts.
- The Week 3–11 slide content (see the "Week by week" table in the README): app 2.0 adapter and strict contract,
  safety net and Page/Review levels, audited limit changes, JWT + roles + per-device keys + access log + optional MFA,
  model fingerprint, latency percentiles, "how sure", recall by group, and the analysis tools in `tools/`.
- 143 automated tests, all passing at hand-over; three notebooks that run end to end.
- Docker files and `docker-compose.yml` (**written but not run**: I had no Docker).
- VS Code settings, launch configurations and tasks (`.vscode/`).

## What only YOU can do (these are where the marks for thinking are)
1. ☐ **Run everything on your own machine** (see README) and fix anything that differs.
2. ☐ **Read and understand every file.** The brief says you must be able to explain every line you hand in.
3. ☐ **Complete `docs/ai-use-declaration.md`** truthfully, and check the university's AI rules / ask your tutor.
4. ☐ **Make it yours**: change the simulator (more problems, your own risk rule), try to beat the model's Critical recall
   (it is 0.899 against a 0.90 target: why, and what would you try?), add or replace an extra feature.
   **Evidence is waiting for your decision:** in `docs/results/trust_scorecard.md` gradient-boosted trees find
   97.0 % of Critical readings (random forest 89.9 %) but do worse when SpO2 drops out. Serve it or not? Argue it in an ADR.
   And `docs/results/model_probe.md` shows the model's blind spot for a single abnormal vital: fix it in the simulator?
5. ☐ **Write** `docs/design-plan.md`, the decisions in `docs/adr/`, `docs/approaches.md`,
   `docs/ethics-security-checklist.md`, the report (`docs/report/`) and the presentation. None of these are written for you.
   Also the *YOUR TURN* parts of `docs/threat-model.md`, `docs/dpia.md` and `docs/model_card.md` (facts are filled in, judgements are not).
6. ☐ **Evidence**: run `docker compose up --build`, take screenshots for every test in `docs/test-plan.md`,
   record `docker images` sizes, two-clinician demo.
7. ☐ **Rehearse** the 10-minute demo with a timer (`docs/report/demo-plan.md`).
8. ☑ **On GitHub**: https://github.com/AlessioAka/smart-vitals-ipms (public, tag `v0.1`). Keep committing and
   pushing at least weekly; the always-on demo (README) picks up each push within 5 minutes.

## Known limits of this hand-over
- Data and labels are simulated; metrics here are not clinical evidence.
- Labels come from a rule, so the model largely re-learns it.
- Tests were run with a plain-Python runner (`tools/run_tests.py`) because pytest was not installable here;
  they are written as pytest-compatible functions, so run `python -m pytest` too.
- Notebooks were executed with `tools/run_notebooks.py` (no Jupyter here); open them in VS Code and Run All.
- Slides for Weeks 1–5 and 7–11 were used. Weeks 6 and 12 were not available, so MQTT (Week 6) is not built:
  check against your own notes.
