# SRE Copilot

> **New here / demoing to judges?** Read [docs/START_HERE.md](docs/START_HERE.md)
> first — a no-jargon explainer of what this is, what's mock vs live, and how
> to demo it. Come back to this file for the technical detail.

**Cursor for SRE.** An AI copilot that investigates Kubernetes incidents the way
a staff engineer does — collect evidence, correlate it, rank root causes by
confidence, and propose a fix that a human must approve before it runs.

> The problem: *the lonely 3 AM page.* An alert fires and an engineer bounces
> across Grafana, Prometheus, Loki, Tempo, `kubectl` and a dozen dashboards just
> to work out what is happening. SRE Copilot does that traversal in one pass and
> shows its work.

---

## What it does

| Capability | How it works |
| --- | --- |
| **System awareness** | Live pods, deployments, nodes, events, CPU/memory from the Kubernetes API |
| **Natural-language investigation** | "Why is checkout failing?" → a full grounded RCA |
| **Root cause analysis** | Rule engine detects signals; LLM refines them into ranked hypotheses |
| **Hypothesis engine** | 2–4 *distinct* causes with calibrated, separated confidences |
| **Timeline reconstruction** | Deploys + k8s events + metric inflections + log bursts, merged and ordered |
| **Evidence-first answers** | Every claim cites an `ev_…` id you can open and inspect |
| **Safe remediation** | Risk, expected outcome, rollback strategy and blast radius per action |
| **Approval workflow** | `proposed → approved → executing → succeeded`; execution is unreachable without approval |
| **Impact prediction** | "What happens if I restart this?" answered *before* you decide |
| **Audit trail** | Append-only: question, reasoning, evidence, action, approver, result |
| **Postmortem generator** | One click → blameless Markdown review, downloadable |
| **Runbook generator** | Converts an investigation into a reusable, command-level runbook |
| **Dependency graph** | Service topology with health overlay and the failing chain highlighted |
| **Explanation levels** | Simple / Intermediate / Technical for different audiences |

---

## Quick start

### Option A — Docker Compose (full stack)

```bash
cp .env.example .env          # optional: add an LLM key
docker compose up --build
```

| Service | URL |
| --- | --- |
| War room UI | http://localhost:3000 |
| API + OpenAPI docs | http://localhost:8000/docs |
| Grafana | http://localhost:3001 |
| Prometheus | http://localhost:9090 |

### Option B — Local dev (no Docker required)

```bash
# backend
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
DATA_SOURCE_MODE=simulated .venv/bin/uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend && npm install && npm run dev
```

Open http://localhost:3000.

### Option C — Against a real cluster

```bash
./scripts/setup-cluster.sh    # creates a kind cluster + demo workloads
./scripts/chaos.sh oom        # inject a real OOMKill cascade
# ask the copilot: "Why is checkout failing?"
./scripts/chaos.sh heal       # restore
```

---

## It works with or without your infrastructure

Two independent fallback layers mean the product is never dead on arrival:

**Telemetry** — each source is probed at startup and resolved independently.
Kubernetes reachable but no Prometheus? You get live cluster state and simulated
metrics. Nothing reachable? The deterministic incident simulator drives
everything. Set `DATA_SOURCE_MODE` to `auto` (default), `live` or `simulated`.

**Reasoning** — the rule engine (signal detection → hypothesis ranking →
remediation planning) runs *unconditionally*. An LLM, when configured, refines
the hypotheses and writes the prose. Without a key you still get ranked
hypotheses, timelines, cited evidence and safe actions. Any LLM failure degrades
that one step to its deterministic equivalent instead of failing the request.

---

## Demo scenarios

Switch live from the header dropdown, or `POST /api/cluster/scenarios`:

| Scenario | Story |
| --- | --- |
| `checkout-oom` | A memory leak in `checkout:3.2.0` exhausts the 512Mi limit → OOMKilled → CrashLoopBackOff → 5xx at the edge |
| `payments-latency` | A slow query saturates the postgres connection pool → p95 up 8x → checkout timeouts |
| `cart-imagepull` | `cart:1.9.3` was rolled out with a tag that does not exist → ImagePullBackOff |
| `healthy` | Steady state, for contrast |

Run the scripted walkthrough end to end:

```bash
./scripts/demo.sh
```

---

## Architecture

```
Next.js war room  ──HTTP + WebSocket──▶  FastAPI
                                          │
                                   LangGraph agent
                triage → collect → correlate → hypothesise → recommend → respond
                                          │
        ┌─────────────────┬───────────────┼────────────────┬──────────────┐
   Kubernetes API     Prometheus         Loki            Tempo      Incident
   (cluster state)     (metrics)         (logs)         (traces)    simulator
                                          │
                            Postgres (audit · incidents · runbooks) · Redis
```

Full detail, including the agent workflow and data-flow diagrams, in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Project layout

```
backend/app/
  collectors/   telemetry sources + registry + the deterministic simulator
  services/     evidence · signals · timeline · hypotheses · remediation ·
                dependencies · incidents · reports · audit
  agents/       LangGraph workflow, nodes, prompts, LLM abstraction
  api/routes/   chat · cluster · incidents · actions · audit
  models/       domain objects, ORM tables, API schemas
frontend/
  app/          war-room page
  components/   health · incident feed · chat · analysis · remediation
  lib/          typed API client mirroring the backend schemas
observability/  prometheus · loki · tempo · grafana · otel-collector
k8s/            kind cluster + demo workloads
scripts/        setup-cluster · chaos · demo
```

---

## Safety model

1. **Approval is structural, not advisory.** `ActionExecutor.execute` refuses any
   action whose status is not `approved`. There is no code path that mutates a
   cluster without a recorded approver.
2. **Dry run by default.** `DRY_RUN_ACTIONS=true` logs and audits the exact
   `kubectl` command instead of applying it.
3. **Every action carries its rollback.** Risk level, expected outcome, rollback
   command and blast radius are computed before the action is ever shown.
4. **The audit log is append-only.** Question, reasoning, cited evidence, action,
   approver, result and timestamp — reconstructable after the fact.
5. **Citations are validated.** Evidence ids the model invents are dropped before
   the answer reaches the UI.

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — components, agent workflow, data flow, schema
- [API reference](docs/API.md) — every endpoint with examples
- [Demo script](docs/DEMO.md) — the 5-minute walkthrough
- [Pitch](docs/PITCH.md) — problem, differentiators, judging strategy

## Tech stack

Next.js 15 · React 19 · Tailwind · FastAPI · LangGraph · Pydantic v2 ·
SQLAlchemy 2 · Postgres · Redis · Prometheus · Loki · Tempo · Grafana ·
OpenTelemetry · Kubernetes (kind) · Docker Compose
