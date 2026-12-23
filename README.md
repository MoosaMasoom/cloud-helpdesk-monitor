# Cloud Helpdesk Monitor

A small, working service-desk tool in **pure Python (standard library only)**:
it triages support tickets by impact/urgency and keywords, assigns them to the
least-loaded agent in the right queue, tracks SLA deadlines and breaches, and
health-checks HTTP endpoints — then renders the whole picture as a text report
or a single static HTML dashboard.

> **Portfolio/lab project** by Moosa Masoom (Master of Information Technology,
> University of Waikato), built to demonstrate cloud/IT-support skills for roles
> in New Zealand. All data is fictional sample data; it is not connected to any
> real ticketing system, cloud account, or employer. No certifications are
> claimed by this project.

## The problem

On a busy service desk, three questions need fast, consistent answers:

1. **How urgent is this ticket, really?** — so a portal outage doesn't sit
   behind a monitor request just because it arrived later.
2. **Who should pick it up, and by when?** — fair assignment plus an SLA
   deadline everyone can see, with breaches flagged before a customer notices.
3. **Are our services actually up?** — the same view should show endpoint
   health next to the queue, because "the site is down" tickets and a failing
   health check are usually the same incident.

Commercial ITSM tools do all this at scale. This project implements the core
logic from scratch, transparently, so every triage decision can be explained.

## Features

- **Ticket model** — typed dataclasses (`Ticket`, `Endpoint`, `CheckResult`),
  enums for impact/urgency/priority/status, UTC timestamps throughout.
- **Explainable triage** — impact × urgency matrix (P1–P4), then keyword
  escalation (e.g. *security breach* → P1/security queue, *cannot login / MFA*
  → P2/account) that can only raise, never lower, priority. Every decision is
  recorded in `triage_reasons`, e.g.
  `keyword 'cannot login' escalates P3 -> P2`.
- **SLA tracking** — P1 = 4h, P2 = 8h, P3 = 24h, P4 = 72h from creation;
  each open ticket is `on_track`, `at_risk` (≤25% of the SLA left) or
  `breached`; resolved tickets never breach.
- **Assignment queue** — category-based queues (account, cloud, hardware,
  network, security, software, general) with least-loaded-agent assignment;
  the queue sorts open-first, then priority, then earliest SLA deadline.
- **Endpoint health checks** — `urllib` GET with timeout, expected-status
  check and latency measurement. HTTP errors (503 etc.) are recorded as
  results; transport failures (DNS, timeout, TLS) are captured, not raised.
  The checker is **injectable**, so tests and the demo run with a fake checker
  and never touch the network.
- **Persistence** — SQLite via stdlib `sqlite3` (tickets + health history,
  latest-result-per-endpoint queries); JSON output for the ticket list.
- **Dashboard** — one self-contained HTML file, inline CSS, no external
  assets, all user text HTML-escaped. Open it in any browser; no server needed.
- **CLI** — `demo`, `add-ticket`, `list`, `triage`, `check`, `dashboard`,
  `report` (see Quickstart).
- **Tests** — 24 `unittest` tests, stdlib only, no network.

## Architecture

```mermaid
flowchart LR
    CLI["cli.py<br/>argparse commands"] --> TRIAGE["triage.py<br/>matrix + keywords<br/>SLA + assignment"]
    CLI --> HEALTH["health.py<br/>urllib checker<br/>(injectable)"]
    CLI --> DEMO["demo.py<br/>fictional sample data<br/>+ fake checker"]
    TRIAGE --> MODELS["models.py<br/>Ticket / Endpoint<br/>CheckResult"]
    HEALTH --> MODELS
    DEMO --> TRIAGE
    CLI --> STORE["store.py<br/>SQLite persistence"]
    STORE --> MODELS
    CLI --> REPORT["report.py<br/>text report"]
    CLI --> DASH["dashboard.py<br/>static HTML, inline CSS"]
    REPORT --> TRIAGE
    DASH --> TRIAGE
```

```text
cloud_helpdesk_monitor/
  models.py     # dataclasses, enums, SLA state
  triage.py     # priority matrix, keyword rules, queues, assignment
  health.py     # HTTP checks with injectable checker
  store.py      # SQLite repository
  dashboard.py  # static HTML generation (escaped, inline CSS)
  report.py     # plain-text report
  demo.py       # fictional sample tickets/endpoints, network-free demo seed
  cli.py        # argparse CLI (demo/add-ticket/list/triage/check/dashboard/report)
tests/          # unittest suite (no network)
docs/           # demo-output.txt, demo-dashboard.html
```

## Quickstart

Requires Python 3.10+. **No dependencies** — nothing to `pip install`
(`requirements.txt` is intentionally empty of packages).

```bash
cd cloud-helpdesk-monitor

# 1. See it work end-to-end with fictional data (no network, no files written)
python3 -m cloud_helpdesk_monitor demo

#    ...and also generate the HTML dashboard from the demo data
python3 -m cloud_helpdesk_monitor demo --dashboard dashboard.html

# 2. Preview triage for a ticket without saving anything
python3 -m cloud_helpdesk_monitor triage "Cannot login after MFA reset" \
    --impact medium --urgency high

# 3. Use a real database file
python3 -m cloud_helpdesk_monitor --db helpdesk.db add-ticket \
    "VPN drops for Hamilton office" --category network --impact medium --urgency medium
python3 -m cloud_helpdesk_monitor --db helpdesk.db list
python3 -m cloud_helpdesk_monitor --db helpdesk.db list --json

# 4. Health-check real endpoints (this one does use the network)
python3 -m cloud_helpdesk_monitor --db helpdesk.db check https://example.com

# 5. Report + dashboard from the database
python3 -m cloud_helpdesk_monitor --db helpdesk.db report
python3 -m cloud_helpdesk_monitor --db helpdesk.db dashboard --out dashboard.html

# 6. Run the tests
python3 -m unittest discover -s tests -v
```

## Demo output (excerpt)

Full output: [`docs/demo-output.txt`](docs/demo-output.txt) ·
Rendered dashboard: [`docs/demo-dashboard.html`](docs/demo-dashboard.html)

```text
Cloud Helpdesk Monitor — demo (fictional data)
==============================================
Tickets: 6 total, 5 open (P1=1 P2=3 P3=0 P4=1)
Open by queue: account=1, cloud=1, hardware=2, network=1
SLA breached: 1   SLA at risk: 0

Queue (open first, then priority, then SLA deadline):
  #1 [P1] Customer portal outage — all users affected (assigned, cloud, Priya (cloud), SLA due 12-23 04:00 UTC, on track)
  #4 [P2] Laptop won't start after update (assigned, hardware, Wiremu (devices), SLA due 12-22 02:35 UTC, breached)
  ...

SLA breaches needing escalation:
  ! #4 [P2] Laptop won't start after update — Wiremu (devices)

Endpoint health (latest check each):
  UP   API gateway        HTTP 200                     88 ms
  UP   Customer portal    HTTP 200                     142 ms
  DOWN Legacy reports     expected HTTP 200, got 503   2040 ms
  UP   Status page        HTTP 200                     61 ms
  Checks OK: 75% of 4 endpoint(s)
```

The demo deliberately includes one ticket aged past its SLA and one endpoint
returning 503, so breach detection and DOWN handling are visible immediately.
Agent names, requesters and `*.example.co.nz` endpoints are fictional.

## Skills demonstrated

- **Python** — typed dataclasses/enums, `argparse` CLI design, clean module
  boundaries, dependency injection for testability.
- **IT support / service-desk practice** — impact/urgency prioritisation,
  SLA management and escalation, queue-based assignment, incident keywords
  (outage, MFA lockout, VPN, security breach), clear user-facing reporting
  and documentation.
- **Cloud/operations concepts** — HTTP health checks, status codes, latency,
  timeouts, uptime percentage, monitoring-style dashboards. (Concepts only:
  this project makes no AWS/cloud API calls and claims no cloud certification.)
- **Data** — SQLite schema and queries, JSON serialisation, UTC time handling.
- **Quality** — 24 network-free unit tests (`unittest`), HTML escaping,
  graceful handling of transport failures, no secrets or credentials anywhere.

## Honest limitations

- This is a **lab/portfolio project**, not production ITSM software: no
  authentication, multi-user access, email ingestion, notifications, audit
  log, or business-hours SLA calendars (SLAs here are simple elapsed hours).
- Keyword triage is intentionally simple and explainable; a real desk would
  tune rules to its own ticket history and review false escalations.
- Health checks are sequential, single-GET checks run on demand — no
  scheduler, retries, alerting, or historical uptime graphs. "Checks OK %"
  is over the latest result per endpoint, not a true time-window uptime SLO.
- Assignment uses a small fictional roster and open-ticket count only — no
  skills matrix, leave, or shift awareness.
- The dashboard is a generated static snapshot, not a live web app.

Natural next steps (not implemented): scheduled checks with alerting,
business-hours SLAs, a small FastAPI/React front end, and deployment of the
dashboard/checker to AWS (e.g. Lambda + S3) as a learning exercise.

## Licence

MIT — see [LICENSE](LICENSE). Copyright © 2026 Moosa Masoom.
