# Architecture

## 1. System overview

```
┌──────────────────────────────────────────────────────────────────────┐
│  Next.js War Room (:3000)                                            │
│  health grid · incident feed · chat · hypotheses · timeline ·         │
│  evidence · dependency graph · approval panel · audit trail           │
└───────────────┬──────────────────────────────┬───────────────────────┘
                │ REST                         │ WebSocket (live steps)
┌───────────────▼──────────────────────────────▼───────────────────────┐
│  FastAPI (:8000)                                                     │
│  /api/chat  /api/cluster/*  /api/incidents/*  /api/actions/*  /api/audit│
└───────────────┬──────────────────────────────────────────────────────┘
                │
┌───────────────▼──────────────────────────────────────────────────────┐
│  LangGraph agent                                                     │
│  triage → collect → correlate → hypothesise → recommend → respond    │
└───────┬───────────────────────┬──────────────────────┬───────────────┘
        │                       │                      │
┌───────▼────────┐   ┌──────────▼─────────┐   ┌────────▼──────────────┐
│ TelemetryGateway│   │ Analysis services  │   │ LLM provider          │
│ k8s/prom/loki/  │   │ evidence · signals │   │ OpenAI · Gemini ·     │
│ tempo · simulator│  │ timeline · hypoth. │   │ heuristic (null)      │
└───────┬────────┘   │ remediation · deps │   └───────────────────────┘
        │            └──────────┬─────────┘
┌───────▼──────────────────────▼───────────────────────────────────────┐
│  Postgres — investigations · incidents · actions · audit · runbooks   │
│  Redis    — cache / ephemeral state                                   │
└──────────────────────────────────────────────────────────────────────┘
```

## 2. Agent workflow

```
              ┌──────────┐
   question ─▶│  triage  │  intent · service · window · which sources to query
              └────┬─────┘
                   │ pasted artefact to explain?
        ┌──────────┴──────────┐
        │ no                  │ yes
   ┌────▼─────┐               │
   │ collect  │  cluster ‖ metrics ‖ logs ‖ traces  (parallel, per plan)
   └────┬─────┘               │
   ┌────▼─────┐               │
   │correlate │  evidence · signals · timeline · dependency graph
   └────┬─────┘               │
   ┌────▼──────┐              │
   │hypothesise│  rule engine baseline → LLM refinement → validated citations
   └────┬──────┘              │
   ┌────▼─────┐               │
   │recommend │  actions with risk · outcome · rollback · blast radius
   └────┬─────┘               │
   ┌────▼─────┐◀──────────────┘
   │ respond  │  answer at the requested explanation level
   └──────────┘
```

Every node is individually defensive. If the LLM call in `triage`,
`hypothesise` or `respond` fails or returns unparseable output, that node falls
back to its deterministic implementation and the run continues. The pipeline
therefore has no single point of failure.

### Why a rule engine *and* an LLM

The rule engine (`services/signals.py`, `services/hypotheses.py`) is the ground
truth. It detects `OOMKilled`, `CrashLoopBackOff`, `ImagePullBackOff`, restart
storms, recent rollouts, CPU/memory pressure, error-rate and latency spikes and
replica shortfalls, then scores them against causal patterns:

```
Rule(required=(OOM_KILLED, RECENT_DEPLOY),
     boosters=(CRASH_LOOP, MEMORY_PRESSURE, ERROR_RATE_SPIKE),
     contradicted_by=(),
     base_confidence=0.62)

confidence = base + 0.09·boosters_present + weight_bonus − 0.25·contradictions
```

The LLM receives those signals, the cited evidence, the timeline *and* the rule
engine's baseline hypotheses, then refines, merges or displaces them. This gives
grounded reasoning with a hard floor on quality: the model can improve the
answer but cannot invent an incident that the telemetry does not show.

## 3. Data flow

```
Kubernetes API ─┐
Prometheus ─────┤
Loki ───────────┼─▶ TelemetryGateway ─▶ EvidenceBuilder ─▶ Evidence[]  (ev_ ids)
Tempo ──────────┤        (per-source            │
Simulator ──────┘         fallback)             ▼
                                        SignalDetector ─▶ Signal[]
                                                │
                        ┌───────────────────────┼────────────────────┐
                        ▼                       ▼                    ▼
                 TimelineBuilder        HypothesisEngine    DependencyGraphService
                        │                       │                    │
                        └───────────┬───────────┴────────────────────┘
                                    ▼
                          RemediationPlanner ─▶ RemediationAction[]
                                    │
                          approval gate (human)
                                    ▼
                            ActionExecutor ─▶ AuditService
```

### Collector resolution

`TelemetryGateway.initialise()` probes each backend once at startup and binds
the reachable implementation per source. Reads are additionally wrapped: if a
live query throws at request time, that single read falls back to the simulator
rather than failing the investigation.

| Source | Live | Fallback |
| --- | --- | --- |
| cluster | Kubernetes API (`kubernetes` client) | `ClusterSimulator.snapshot()` |
| metrics | Prometheus `query_range` | `ClusterSimulator.metrics()` |
| logs | Loki `query_range` | `ClusterSimulator.logs()` |
| traces | Tempo `/api/search` | `ClusterSimulator.traces()` |

### The simulator

`collectors/simulator.py` is a scenario engine, not a fixture dump. Each
`Scenario` subclass declares a fault offset from *now* and hooks that mutate pod
state, deployment state, events, logs, error rates and latency curves. Metrics
are generated as functions of time, so memory sawtooths on each OOM kill,
throughput drops as replicas die, and the reconstructed timeline lines up with
the injected fault every run. Seeded RNG keeps pod names and baselines stable
between polls.

## 4. Database schema

```
investigations                     incidents
──────────────                     ─────────
id            PK                   id            PK
created_at    idx                  title
question                           service       idx
intent                             namespace
service       idx                  severity      idx
namespace                          status        idx
answer                             started_at
summary                            detected_at
confidence                         resolved_at
duration_ms                        summary
llm_used                           payload       JSON (full Incident)
incident_id   idx
payload       JSON (full Investigation)

actions                            audit_log
───────                            ─────────
id            PK                   id            PK
created_at    idx                  timestamp     idx
type                               actor
namespace                          event         idx
target                             question
status        idx                  reasoning
risk                               action_id     idx
approver                           action_type
result                             target
investigation_id idx               approver
payload       JSON                 result
                                   payload       JSON (incl. evidence_ids)
runbooks
────────
id PK · created_at idx · title · service idx · trigger · content · investigation_id
```

The `payload` columns store the full Pydantic document so investigations round
trip losslessly, while the promoted columns keep the feed and audit queries
indexable.

## 5. Key design decisions

**Evidence has identity.** Every observation becomes an `Evidence` object with a
stable `ev_…` id. Signals cite evidence ids, hypotheses cite evidence ids, the
answer cites them inline, and the UI resolves them. Model-invented ids are
filtered against the real set before display, so a citation in the UI is always
real.

**Confidence is separated, not just sorted.** `HypothesisEngine._normalise`
forces a gap between ranked hypotheses so "87% / 65% / 41%" reads unambiguously
rather than three near-identical numbers.

**Causality outranks loudness.** In the incident feed an `ImagePullBackOff`
outranks the error-rate spike it caused (`CAUSALITY_RANK`), so the root cause is
never buried under its own downstream symptoms.

**Approval is enforced in the executor, not the UI.** `ActionExecutor.execute`
returns `FAILED` for any action not in `approved` state. A UI bug cannot cause
an unapproved mutation.

**The frontend types mirror the backend domain.** `lib/types.ts` is a direct
mirror of `models/domain.py`, so a schema change surfaces as a TypeScript error
rather than a runtime `undefined`.
