<div align="center">

# Smart Vitals

**A remote patient monitoring prototype: wearables send vital signs, a machine-learning model spots patients who are getting worse, and their own clinician is alerted.**

![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/API-Flask-000000?logo=flask)
![scikit-learn](https://img.shields.io/badge/model-scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![Tests](https://img.shields.io/badge/tests-143%20passing-2E7D32)
![Data](https://img.shields.io/badge/data-100%25%20simulated-6A1B9A)

CMS22301 Intelligent Systems and Emerging Technologies · Ravensbourne University London

</div>

![The clinician's overview: own patients only, most urgent first, with live alerts](docs/images/overview.png)

> **All patients and readings are invented by a simulator. No real patient data is used anywhere.
> This is a teaching prototype, not a medical device.**

## Contents

[What it does](#what-it-does) · [Screenshots](#screenshots) · [How it works](#how-it-works) ·
[Results](#results) · [Run it yourself](#run-it-yourself) · [Project layout](#project-layout) ·
[Security and privacy](#security-and-privacy) · [Testing](#testing) · [Documentation](#documentation) ·
[Limits](#limits) · [About](#about)

## What it does

People recovering at home after a hospital stay can get worse at night with nobody watching.
Smart Vitals keeps an eye on them for the fictional *MedLink Community Health Trust*:

1. **Collects** heart rate, oxygen (SpO2), blood pressure, temperature and glucose every minute from simulated wearables.
2. **Cleans** each reading: impossible values, resent copies, late readings and silent sensors are all handled.
3. **Classifies** each reading as **Normal**, **Warning** or **Critical** with a trained random forest, backed by a fixed safety net.
4. **Alerts** the patient's own clinician on Critical, once per episode, with the vitals that caused it.
5. **Shows** each clinician only their own patients on a dashboard with trend charts and personal alert limits.

## Screenshots

| A patient's page | The admin's access log |
|---|---|
| ![Patient page with latest vitals, model confidence and 3-hour trend charts](docs/images/patient.png) | ![Access log: every log-in and record opened, with response times and no patient data](docs/images/accesslog.png) |
| Latest vitals, how sure the model is, and trends over 1, 3 or 6 hours (gaps are missing readings, shown honestly). | Every log-in, failed log-in and record opened. The admin sees response times but never vital signs. |

## How it works

![Architecture: simulator and edge node, API with model and database, clinician dashboard](docs/architecture.png)

| Step | Where | What happens |
|---|---|---|
| 1 | **Simulator** | 20 invented patients send one reading a minute, with deliberate faults (glitches, duplicates, late and missing readings, stuck sensors). |
| 2 | **Edge node** (the phone) | Blanks impossible values, gives an offline early warning, and buffers readings when the network is down. |
| 3 | **API** | Checks each reading against a strict contract (`422` if broken), recognises resent copies (`200`, no second alert), and cleans the reading with the same pipeline used in training. |
| 4 | **Model** | A random forest labels the reading. A safety net always pages for SpO2 < 88, systolic < 90 or glucose < 70. A clinician's own limits can raise a status, never lower it. |
| 5 | **Alerts** | One alert per episode, escalated if nobody acknowledges it within 15 minutes. |
| 6 | **Dashboard** | Own patients only, most urgent first, refreshed every 15 seconds. |

More detail: [docs/architecture.md](docs/architecture.md) and the API contract in [docs/api.md](docs/api.md).

## Results

All numbers are from **simulated** data, measured on 20 test patients the model never saw during training.

| Model | Accuracy | Finds Critical readings (recall) | Precision on Critical |
|---|---|---|---|
| Always say "Normal" (baseline) | 0.901 | 0.000 | 0.000 |
| Logistic regression | 0.953 | 0.798 | 0.598 |
| **Random forest (in use)** | **0.989** | **0.899** | **0.944** |

- Accuracy alone is misleading: a model that never raises an alarm still scores 0.901.
- Of 168 truly Critical test readings, the forest never called one Normal; 17 were called Warning.
- Splitting by patient matters. Splitting by random rows lets the same patient appear in training and testing, and inflates accuracy to 0.995.

**Fault test** (150 simulated minutes, 2,929 messages):

| Check | Result |
|---|---|
| Server errors | 0 |
| Resent copies recognised | 123 of 123 |
| False alerts from glitched readings | 0 |
| Real Critical episodes alerted | 5 of 5 |

Full results, including recall by patient group and a carbon estimate, are in [docs/results/](docs/results/).

## Run it yourself

You need **Python 3.12 or newer**. On a Mac use `python3` for the first command.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                 # settings and the demo password
python -m src.train                  # train and compare the models (writes docs/results/)
python -m pytest                     # run all the tests
```

Then start the system in two terminals:

```bash
python -m app.main                   # terminal 1: API and dashboard on http://localhost:8000
python -m simulator.run_simulator    # terminal 2: sends 150 minutes of readings, faults included
```

Open **http://localhost:8000/dashboard/login**. The demo password is the `DEMO_PASSWORD` in your `.env` file.

| Log in as | Role | Sees |
|---|---|---|
| `C01`, `C02`, `C03`, `C04` | Clinician | Their own five patients only |
| `A01` | Admin | The access log and response times, never vital signs |

<details>
<summary><b>Other ways to run it</b> (Docker, VS Code, always-on demo)</summary>

**Docker:** with Docker Desktop installed, run `docker compose up --build`. The API and the simulator each run in a
container, and readings are kept in a volume. *(The Docker files follow the Week 8 pattern but have not yet been run on
this project's build machine.)*

**VS Code:** open the folder, install the recommended extensions, and use **Run and Debug** or **Terminal → Run Task**
for the API, simulator, training and tests.

**Always-on demo (macOS):** `bash deploy/install_macos.sh .env` starts the system at every login in **live mode**
(one reading a minute per patient on the real clock). It restarts anything that stops, pulls new commits from GitHub
every 5 minutes, and deletes data older than 7 days. It uses port 8000, so start a development copy with `PORT=8001`.
Stop it with `launchctl bootout gui/$(id -u)/com.smartvitals.ipms`.

The API listens on this computer only (`127.0.0.1`). Set `HOST=0.0.0.0` to open it to your network.
</details>

## Project layout

| Folder | What is inside |
|---|---|
| [`simulator/`](simulator/) | The wearable feed with deliberate faults, and the edge node |
| [`src/`](src/) | Labelling rules, risk groups, cleaning pipeline, models, training, drift monitoring |
| [`app/`](app/) | The API: contract, de-duplication, classification, alerts, limits, log-in, tokens, storage |
| [`dashboard/`](dashboard/) | Clinician pages and trend charts |
| [`tools/`](tools/) | Analysis scripts: fault report, fairness scorecard, carbon, clustering, model probe |
| [`tests/`](tests/) | 143 automated tests, traced to the requirements |
| [`notebooks/`](notebooks/) | Three notebooks: first model, data pipeline, fault test and timing |
| [`deploy/`](deploy/) | The always-on macOS service |
| [`docs/`](docs/) | Design, decisions, results and evidence (see below) |

## Security and privacy

- **Log-in:** passwords hashed with PBKDF2 (1,000,000 rounds, own salt per account); an ID is paused for 15 minutes after 5 failed attempts; optional two-factor codes (TOTP).
- **Tokens:** signed API tokens expire after 15 minutes and are cancelled at log-out.
- **Least privilege:** clinicians see only their own patients; each device has its own key and can only send for its own patient; the admin sees the access log but no vital signs.
- **Integrity:** the model file's fingerprint (SHA-256) is checked before it is loaded, so a swapped file is refused.
- **Privacy:** no names are stored; the research export is k-anonymous. See [docs/threat-model.md](docs/threat-model.md) and [docs/dpia.md](docs/dpia.md).

## Testing

```bash
python -m pytest            # or: python tools/run_tests.py
```

143 tests, grouped T1–T22 and traced to the brief's requirements R1–R11 in [docs/test-plan.md](docs/test-plan.md).
They cover the API, alerts, access control, fault handling, the edge node, charts, drift, security and the analysis tools.

<details>
<summary><b>Week by week: what each module topic added</b></summary>

| Week | Topic | Where it is |
|---|---|---|
| 1–2 | Problem framing, supervised learning, baselines | `src/rules.py`, `src/model.py`, `docs/results/first_model.md` |
| 3 | Unsupervised learning: k-means, silhouette, DBSCAN, PCA | `tools/patient_clusters.py` → `docs/results/clusters.md` |
| 4 | IoT data, edge vs cloud cleaning | `simulator/edge.py`, `src/pipeline.py`, `tools/cleaning_check.py` |
| 5 | Data pipelines, data health, honest charts | `src/pipeline.py`, `dashboard/charts.py` |
| 7 | Scaling: latency percentiles, retries with backoff | `GET /metrics` (p50/p95/p99), `simulator/run_simulator.py` |
| 8 | The API as a contract, status codes, Docker | `app/main.py`, `docs/api.md`, `docker-compose.yml` |
| 9 | Schema drift, strict contracts, hybrid alerting | `app/contract.py`, safety net in `app/alerts.py`, `tools/probe_model.py` |
| 10 | Security and privacy | `app/tokens.py`, `src/devicekeys.py`, `app/totp.py`, `tools/research_export.py` |
| 11 | Responsible AI, fairness, sustainability | model confidence, `tools/trust_scorecard.py`, `tools/carbon.py`, `docs/model_card.md` |

</details>

## Documentation

| Document | What it covers |
|---|---|
| [Architecture](docs/architecture.md) · [API contract](docs/api.md) | How the parts fit and talk to each other |
| [Decisions (ADRs)](docs/adr/) | Model choice, edge/cloud split, API and containers |
| [Assumptions](docs/assumptions.md) | Every assumption the code makes (A1–A22) |
| [Results](docs/results/) | Model comparison, fault report, fairness, carbon, clustering, model probe |
| [Model card](docs/model_card.md) | What the model is for, how it was tested, where it fails |
| [Test plan](docs/test-plan.md) · [Requirements checklist](docs/requirements-checklist.md) | Evidence for each requirement |
| [Threat model](docs/threat-model.md) · [DPIA](docs/dpia.md) · [Ethics checklist](docs/ethics-security-checklist.md) | Security, privacy and ethics |

## Limits

- **Simulated data and rule-made labels.** The labels come from a points rule inspired by NEWS2, so the model largely re-learns that rule. The scores say nothing about clinical safety.
- **Blind spot.** The model under-calls a single abnormal vital when everything else is calm ([model probe](docs/results/model_probe.md)); the safety net covers the most dangerous cases.
- **Prototype stack.** SQLite, the Flask development server and plain HTTP are fine for a demo, not for a hospital.
- **Alerts stay on the dashboard.** There is no SMS, email or push notification.
- Not a medical device and not clinically validated.

## About

Built by **Alessio Akabuogu** for CMS22301 Intelligent Systems and Emerging Technologies at Ravensbourne University London.
An AI coding assistant helped build and test parts of this repository; [docs/ai-use-declaration.md](docs/ai-use-declaration.md)
records exactly where. For the student's own to-do list, see [START_HERE.md](START_HERE.md).

**Main source:** Royal College of Physicians (2017) *National Early Warning Score (NEWS) 2*. London: RCP.
