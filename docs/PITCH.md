# SRE Copilot — pitch

## 1. The problem

**The lonely 3 AM page.** An alert fires. One engineer, half awake, opens
Grafana → Prometheus → Loki → Tempo → `kubectl describe` → the deploy history →
Slack. Six context switches before they have a *theory*, let alone a fix.

The cost is not the outage. It's **MTTR spent on tool traversal** — and the fact
that the quality of the response depends entirely on which engineer happened to
be on call.

## 2. The insight

Every existing "AI for observability" product summarises logs. That is the wrong
job. A senior SRE doesn't summarise logs — they **form competing hypotheses and
then hunt for the evidence that discriminates between them**.

So we built the reasoning loop, not the summariser:

> collect evidence → correlate across sources → rank *competing* causes with
> calibrated confidence → propose the least destructive fix → make a human
> approve it → record everything.

## 3. What makes it different

**1. It gives you three answers, not one.** A ranked hypothesis engine with
separated confidences (90% / 66% / 61%), each with a mechanism, supporting
evidence, and what would *disprove* it. Real incidents are ambiguous; a tool
that hides that is lying to you.

**2. The reasoning has a floor.** A deterministic rule engine detects signals and
scores causal patterns *before* the LLM is ever called. The model refines that
baseline; it cannot invent an incident the telemetry doesn't show. Pull the API
key and the product still works. Most demos die without their key — this one
degrades one notch.

**3. Every claim is citable.** Evidence has stable ids. Signals cite them,
hypotheses cite them, the prose cites them inline, and the UI resolves them.
Model-invented ids are filtered out before display. You can audit the machine's
reasoning the way you'd audit a colleague's.

**4. Approval is structural.** `ActionExecutor.execute` refuses any action not in
`approved` state. Not a UI checkbox — a state machine. Plus risk level, expected
outcome, rollback command and blast radius on every proposal, and **impact
prediction** so you know the consequence *before* you decide.

**5. It closes the loop.** One click turns the investigation into a blameless
postmortem with assignable action items, and another turns it into a reusable
runbook with real commands. The next 3 AM page starts from something.

**6. It runs anywhere.** Live Kubernetes + Prometheus + Loki + Tempo when you
have them; a deterministic scenario simulator when you don't; any mix of the two,
resolved per source. Judges see the same demo on a laptop with no cluster.

## 4. Architecture in one line

Next.js war room → FastAPI → LangGraph agent
(`triage → collect → correlate → hypothesise → recommend → respond`)
→ pluggable telemetry gateway → Postgres audit trail.

Full detail: [ARCHITECTURE.md](ARCHITECTURE.md).

## 5. Demo arc

| Time | Beat |
| --- | --- |
| 0:00 | The 3 AM page — the incident is already detected and named |
| 0:20 | "Why is checkout failing?" → live agent trace, cited answer |
| 1:00 | Ranked hypotheses — the differentiator |
| 1:45 | Timeline: deploy at 09:11, first OOM at 09:17. That gap is the diagnosis |
| 2:30 | Impact prediction → human approval → audited execution |
| 3:30 | One-click postmortem + runbook |
| 4:15 | Switch scenario live; explain the no-LLM, no-cluster fallback |

## 6. Judging strategy

**Lead with the hypothesis panel, not the chat.** Everyone has a chatbot.
Nobody has calibrated competing hypotheses with evidence citations.

**Say the fallback out loud.** "This just ran with no LLM key and no cluster."
Judges have watched three demos die on a missing API key. Engineering for
degradation *is* the maturity signal.

**Show the approval refusal.** Approving twice returns 409. That thirty seconds
answers "would you let this near production?" better than any slide.

**Name the causality ranking.** ImagePullBackOff outranks the error-rate spike it
caused. It's a small thing that proves the system reasons about cause, not
severity.

### Requirement coverage

| Requirement | Where |
| --- | --- |
| Docker & Docker Compose | `docker-compose.yml` — 9 services |
| CNCF project(s) | Kubernetes, Prometheus, OpenTelemetry, Loki, Tempo, Grafana, Redis |
| LLM agent framework | LangGraph state graph, 6 nodes, conditional routing |
| Observability stack | Prometheus + Loki + Tempo + Grafana + OTel Collector, provisioned |
| Modular architecture | collectors / services / agents / api / models, interface-driven |
| Production quality | Typed end to end, per-source fallback, append-only audit, enforced approval gate |

## 7. What's next

- **Learn from outcomes** — feed approved/rejected decisions back into rule
  weights so confidence calibrates against what actually fixed things.
- **Alertmanager webhook** — investigate automatically on page, so the RCA is
  waiting when the human opens their laptop.
- **Multi-cluster** and a real dependency graph derived from trace topology
  rather than a declared one.
- **Progressive delivery gate** — the copilot halts a rollout on SLO burn,
  turning the postmortem's top action item into a product feature.
