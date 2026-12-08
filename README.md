<div align="center">

<br />

# ◉ NightShift - SRE Copilot

<br />

![NightShift - SRE Copilot mockup](photos/mockup1.png)

### The 3 AM page, investigated in one pass.

An evidence-first AI incident commander for Kubernetes and containerized
systems. Ask a question in plain English; SRE Copilot gathers telemetry,
connects the clues, ranks competing root causes, and proposes a safe fix that
still requires a human approval.

<br />

[![Demo](https://img.shields.io/badge/status-hackathon%20demo-22c55e?style=for-the-badge)](docs/DEMO.md)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/UI-Next.js-111827?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org/)
[![LangGraph](https://img.shields.io/badge/agent-LangGraph-7c3aed?style=for-the-badge)](https://langchain-ai.github.io/langgraph/)
[![OpenTelemetry](https://img.shields.io/badge/telemetry-OpenTelemetry-f97316?style=for-the-badge&logo=opentelemetry&logoColor=white)](https://opentelemetry.io/)
[![Kubernetes](https://img.shields.io/badge/runtime-Kubernetes-326ce5?style=for-the-badge&logo=kubernetes&logoColor=white)](https://kubernetes.io/)

<br />

> **The problem:** at 3 AM, an on-call engineer should be fixing the incident,
> not manually joining six dashboards into a theory.

</div>

---

## The short version

Most observability tools show you more data. SRE Copilot turns that data into a
defensible decision:

```text
question → telemetry → evidence → signals → hypotheses → safe action → audit trail
```

Try asking:

> **“Why is checkout failing?”**

The copilot returns the bottom line, cited evidence, a reconstructed timeline,
ranked hypotheses with confidence, dependency impact, and an approval-gated
remediation plan.

### Why this is not just a chatbot

| Typical log chatbot | SRE Copilot |
| --- | --- |
| Summarizes whatever text it receives | Correlates cluster state, metrics, logs and traces |
| Gives one confident-sounding answer | Ranks competing causes and shows what supports each |
| Treats the model as the source of truth | Uses deterministic signal rules as the quality floor |
| Suggests a command in prose | Computes risk, rollback, downtime and blast radius |
| Leaves an engineer to reconstruct the incident | Produces an auditable investigation and postmortem |

---

## What the war room shows

The Next.js interface is designed as an incident canvas, not a chat window:

- **System Health** — service readiness, replicas, resources, errors and latency
- **Incident Feed** — problems detected before anyone files a ticket
- **AI Investigation** — streamed triage, collection, correlation and response steps
- **Hypotheses** — distinct root-cause theories with confidence and evidence
- **Timeline** — deployments, failures, metric inflections and propagation order
- **Evidence** — inspectable `ev_…` facts behind every claim
- **Graph** — dependency topology with the failing chain highlighted
- **Fixes** — impact prediction, approval, rollback and execution status
- **Audit** — a durable record of questions, reasoning, approvals and results

The interface is intentionally flashy for a demo, but the underlying contract is
serious: the UI never bypasses the executor's approval state machine.

---

## 60-second demo

### Fastest path: deterministic, no API key required

Install Docker Desktop and start its engine first. The first build needs network
access to download images and dependencies; subsequent simulated investigations
do not need a cluster or LLM API key.

```bash
# from the repository root
cd night-shift

cp .env.example .env
sed -i.bak 's/^DATA_SOURCE_MODE=.*/DATA_SOURCE_MODE=simulated/' .env
sed -i.bak 's/^LLM_PROVIDER=.*/LLM_PROVIDER=heuristic/' .env

docker compose up --build
```

Open the war room at **[localhost:3000](http://localhost:3000)**.

| Surface | URL |
| --- | --- |
| War room | [localhost:3000](http://localhost:3000) |
| API health | [localhost:8000/health](http://localhost:8000/health) |
| OpenAPI | [localhost:8000/docs](http://localhost:8000/docs) |
| Grafana | [localhost:3001](http://localhost:3001) |
| Prometheus | [localhost:9090](http://localhost:9090) |

Ask **“Why is checkout failing?”**, open Hypotheses, then show the Fixes and
Audit tabs. The simulator makes this path repeatable without a cluster or LLM key after
the images have been built.

### Rehearse the entire flow from the terminal

```bash
./scripts/demo.sh
```

This walks through health, incident detection, natural-language investigation,
impact prediction, approval, postmortem generation and the audit trail.

---

## Three operating modes

SRE Copilot separates **what failed** from **where the facts came from**. The
reasoning pipeline is the same in every mode.

| Mode | Cluster / telemetry source | Best for |
| --- | --- | --- |
| `simulated` | Deterministic scenario engine | A guaranteed, repeatable judge demo |
| `auto` | Kubernetes, Docker Compose, Prometheus, Loki and Tempo when reachable; per-source fallback otherwise | Everyday development (default) |
| `live` | Probes real infrastructure and observability backends, with simulator fallback in the current collector | Testing live integrations; inspect source provenance |

### Live Docker target: Astronomy Shop

The repository contains the copilot and its observability stack. The target
microservices can run as a separate Docker Compose project named `otel-demo`.
When the backend runs locally with Docker access, the Docker collector converts
that project into the same `ClusterSnapshot` used by the Kubernetes collector.

```bash
# in the target Astronomy Shop project
docker compose -p otel-demo up -d

# in this repository, with the observability stack available
cd backend
DATA_SOURCE_MODE=auto .venv/bin/uvicorn app.main:app --reload --port 8000

# in a second terminal, from the repository root
cd frontend && npm run dev
```

Now stopping a target service is a real incident input:

```bash
docker stop payment
# ask the copilot: “What is unhealthy right now?”
docker start payment
```

Install the backend and frontend dependencies as described in [Local development](#local-development)
before starting these processes. The response should identify the stopped container, cite the live Docker
evidence, and propose a restart behind approval. Stop two services and the
cluster-wide investigation reports both—not only the last one it saw.

### Live Kubernetes target: kind

```bash
./scripts/setup-cluster.sh
cd backend
DATA_SOURCE_MODE=auto .venv/bin/uvicorn app.main:app --reload --port 8000

# in a second terminal, from the repository root
./scripts/chaos.sh oom
```

Ask **“Why is checkout failing?”**, then heal the workload:

```bash
./scripts/chaos.sh heal
```

Install the backend dependencies as described in [Local development](#local-development)
before starting the API. This is a real local Kubernetes path. `kind` runs Kubernetes nodes in Docker;
it is separate from the Docker Compose services that run the copilot itself.

---

## How one question becomes an incident decision

```mermaid
flowchart LR
    Q[Plain-English question] --> T[Triage]
    T --> C[Collect in parallel]
    C --> R[Correlate evidence]
    R --> S[Detect signals]
    S --> H[Rank hypotheses]
    H --> P[Plan remediation]
    P --> A{Human approval}
    A -->|approved| X[Execute + audit]
    A -->|rejected| Z[Record decision]
    H --> W[Grounded answer]
    R --> W
```

The agent graph is:

```text
triage → collect → correlate → hypothesise → recommend → respond
```

Each telemetry source is queried independently. If Prometheus is unavailable,
the cluster can still be live while metrics fall back; if the LLM fails, the
deterministic rule engine still returns a usable investigation. The current collector
also falls back to simulated data in `live` mode when a source is unavailable or
a read fails. Source information identifies configured collectors, but a failed
read can still fall back; check backend logs before treating an observation as live.

### The evidence contract

Every raw observation becomes an evidence object with an `ev_…` identity:

```text
Evidence → Signal → Hypothesis → Answer / Remediation → Audit record
```

Model-invented evidence IDs are discarded before they reach the UI. Confidence
comes from deterministic signal scoring first; the LLM can improve phrasing and
refine a real incident, but it cannot manufacture a healthy-cluster outage.

---

## Architecture

```text
┌──────────────────────────────┐       REST + WebSocket
│ Next.js incident war room    │◀──────────────────────────────┐
└──────────────┬───────────────┘                               │
               ▼                                               │
┌──────────────────────────────┐                                │
│ FastAPI API                  │                                │
│ chat · cluster · actions     │                                │
│ incidents · audit · reports  │                                │
└──────────────┬───────────────┘                                │
               ▼                                               │
┌──────────────────────────────┐                                │
│ LangGraph investigation      │                                │
│ triage → collect → RCA       │                                │
└──────────────┬───────────────┘                                │
               ▼                                               │
┌───────────────────────────────────────────────────────────────┐
│ TelemetryGateway                                               │
│ Kubernetes · Docker Compose · Prometheus · Loki · Tempo       │
│                         + scenario simulator fallback         │
└──────────────┬───────────────────────────────┬────────────────┘
               ▼                               ▼
      Evidence / signals / RCA          Postgres + Redis
               │                               │
               └───────────────┬───────────────┘
                               ▼
                       Approval-gated actions
```

### The Compose stack in this repository

`docker-compose.yml` brings up the copilot platform: backend, frontend,
Postgres, Redis, Prometheus, Loki, Tempo, Grafana and the OpenTelemetry
Collector. The target Astronomy Shop is intentionally a separate workload: it
is the system being investigated, not the copilot's own control plane.

---

## Safety is a product feature

Remediation is designed to be demoable without being reckless:

1. Every proposed action is `proposed` until an explicit approver changes it to
   `approved`.
2. The executor refuses to run anything that is not approved.
3. `DRY_RUN_ACTIONS=true` is the default, so execution records the command and
   result without mutating infrastructure.
4. Each action includes risk, expected outcome, rollback strategy and blast
   radius.
5. Impact prediction estimates downtime and downstream services before approval.
6. The audit trail records the question, evidence, decision, approver and result.

For a real environment, keep dry-run enabled until the complete approval and
rollback process has been reviewed.

---

## Scenario library

The simulator is a scenario engine rather than a static fixture. It generates
pod state, deployment history, metric curves, logs and events relative to the
current time, so the timeline remains coherent on every run.

| Scenario | Failure story | Likely response |
| --- | --- | --- |
| `checkout-oom` | A memory leak exhausts the checkout limit, causing OOMKills and CrashLoopBackOff | Roll back or increase memory after impact review |
| `payments-latency` | A slow dependency saturates the request path and pushes checkout latency up | Investigate the dependency chain; scale only with evidence |
| `cart-imagepull` | A rollout references an image that cannot be pulled | Roll back the bad deployment |
| `healthy` | No incident; all services nominal | Prove the copilot does not invent an outage |

Switch scenarios from the UI dropdown or through the cluster scenario API.

---

## Local development

### Prerequisites

- Docker Desktop
- Python 3.11+ and Node.js 18+
- `kubectl` and `kind` only for the Kubernetes path
- Optional: an OpenAI or Gemini API key

### Backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
DATA_SOURCE_MODE=simulated .venv/bin/uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

If port `3000` is already in use, inspect it before killing anything:

```bash
lsof -nP -iTCP:3000 -sTCP:LISTEN
```

### Troubleshooting and shutdown

- **A port is already in use:** use `lsof -nP -iTCP:<port> -sTCP:LISTEN`
  to identify the process. Compose publishes ports including 3000, 8000, 5432,
  6379 and 9090; stop or reconfigure the conflicting service before retrying.
- **The API is not ready:** run `docker compose ps` and
  `docker compose logs backend` from the repository root, then check
  `http://localhost:8000/health`.
- **Unexpected simulated data:** inspect the sources in `/health` or the cluster
  health response and inspect backend logs. Unreachable collectors and failed
  reads can fall back to the simulator, including in `live` mode; the source
  label alone does not indicate a per-read fallback.
- **Stop the Compose stack:** run `docker compose down` from the repository
  root. The named Postgres volume remains available for a later restart.

### Optional LLM configuration

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.6-flash
GEMINI_API_KEY=your-key
```

The heuristic provider is the reliable baseline and needs no key. Never commit
`.env` or expose a real API key in a screenshot, issue or demo recording.

---

## API quick reference

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Service, source and LLM status |
| `POST /api/chat` | Run a complete investigation |
| `GET /api/cluster/health` | Current workload health and source provenance |
| `GET /api/cluster/metrics` | Metric series used by the war room |
| `POST /api/incidents/scan` | Detect and reconcile active incidents |
| `POST /api/actions/{id}/approve` | Approve a proposed action |
| `POST /api/actions/impact` | Predict impact before approval |
| `GET /api/audit` | Inspect the audit trail |

The complete endpoint guide is in [docs/API.md](docs/API.md), and interactive
OpenAPI docs are available at `/docs` when the backend is running.

---

## Repository map

```text
backend/app/
├── agents/       LangGraph workflow, prompts and LLM adapter
├── collectors/   Kubernetes, Docker, Prometheus, Loki, Tempo and simulator
├── services/     evidence, signals, timeline, hypotheses, remediation, audit
├── api/routes/   chat, cluster, incidents, actions and audit endpoints
└── models/       domain models, persistence models and API schemas
frontend/
├── app/          war-room page and global styling
├── components/   health, chat, analysis, fixes, incidents and reports
└── lib/          typed API client and shared frontend types
observability/    Prometheus, Loki, Tempo, Grafana and OTel configuration
k8s/              kind cluster configuration and demo workloads
scripts/          setup-cluster, chaos injection and end-to-end demo
docs/             architecture, API, demo, pitch and judge briefing
```

---

## Demo narrative for judges

1. **The page:** “Checkout is failing. Normally I would open six tools.”
2. **The question:** Ask “Why is checkout failing?” in natural language.
3. **The differentiator:** Open Hypotheses and show competing, cited causes.
4. **The proof:** Walk through Timeline, Evidence and the dependency Graph.
5. **The safety moment:** Predict impact, approve a dry-run fix, and show Audit.
6. **The resilience moment:** switch to another scenario—or remove the LLM key.

The full five-minute script is in [docs/DEMO.md](docs/DEMO.md). For a plain
English explanation of what is live, simulated and optional, start with
[docs/START_HERE.md](docs/START_HERE.md).

---

## Documentation

- [Start here](docs/START_HERE.md) — the no-jargon project and demo briefing
- [Demo script](docs/DEMO.md) — minute-by-minute judging walkthrough
- [Architecture](docs/ARCHITECTURE.md) — agent graph and data flow
- [API reference](docs/API.md) — endpoints and payloads
- [Pitch](docs/PITCH.md) — problem, differentiation and judging strategy

---

## What we would build next

- Alertmanager webhook ingestion so the investigation starts when the page fires
- Trace-derived topology instead of a declared dependency graph
- Multi-cluster investigation with tenant-scoped audit trails
- Outcome feedback to calibrate rule weights against approved fixes
- Progressive delivery gates that pause a rollout when SLO burn is detected

---

<div align="center">

**A senior SRE that never sleeps, always shows its work, and asks before it acts.**

</div>
