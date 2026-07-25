# Demo script — 5 minutes

## Before you start

```bash
docker compose up -d --build          # or the local dev commands in the README
open http://localhost:3000
```

Confirm the header shows the scenario **"checkout OOMKilled after v3.2.0
rollout"** and a red *incident in progress* dot. If you have an LLM key in
`.env`, the header badge reads `openai`/`gemini` instead of `heuristic`.

Have a second terminal ready with `./scripts/demo.sh` in case you want to show
the API surface.

---

## The narrative

### 0:00 — The 3 AM page (20s)

> "It's 3 AM. Checkout is throwing 5xx. Today you'd open Grafana, then
> Prometheus, then Loki, then `kubectl describe`, then the deploy history — six
> tools before you even have a theory. Here's the same page with a copilot."

Point at the left rail: `checkout` is **degraded**, 2/4 replicas, memory bar red,
error rate 46%. The incident feed already says **"checkout pods are being
OOMKilled"** — nobody filed that, it was derived from telemetry.

### 0:20 — Ask in plain English (40s)

Type: **"Why is checkout failing?"**

Narrate the agent trace as it streams:

> "Triage decides what this question needs. Collect pulls cluster state,
> metrics, logs and traces in parallel. Correlate turns them into cited
> evidence. Then it ranks hypotheses, plans a fix, and writes the answer."

The answer lands with a **Bottom line**, **What I found** with `ev_…` citations,
a **Timeline**, and a **Recommended next step**.

> "Note the footer: 21 evidence items, sub-second, and every claim carries an
> evidence id."

### 1:00 — It doesn't give one answer (45s)

Open the **Hypotheses** tab.

> "This is the difference between a log summariser and an SRE. It gives ranked,
> competing explanations with separated confidences."

- **90%** — Memory leak introduced by the most recent checkout rollout
- **66%** — Insufficient healthy replicas for offered load
- **61%** — Latency bottleneck in the request path
- **55%** — Start-up failure stuck in CrashLoopBackOff

Expand the top one: mechanism, why the evidence fits, what would disprove it,
and the supporting evidence cards.

> "And these numbers aren't the model's vibe. A deterministic rule engine scores
> the signals first; the LLM refines that baseline. Pull the API key out and this
> panel still works — I'll show you."

### 1:45 — Show your work (45s)

**Timeline** tab:

```
09:11  Deployment checkout rolled out (rev 14, image 3.2.0)
09:17  OOMKilling: Pod/checkout-7d9f6c-ak20
09:18  checkout error rate rose
09:19  BackOff: Back-off restarting failed container
09:19  Customer impact began — error rate crossed the 5% SLO
```

> "Deploy at 09:11, first kill at 09:17. That six-minute gap *is* the diagnosis,
> and it was reconstructed from four different sources."

**Evidence** tab: filter to `log`, show the `OutOfMemoryError` stack frame and
`exitCode=137`. **Graph** tab: the failing chain `checkout → frontend →
api-gateway → users`.

### 2:30 — Safe remediation (60s)

**Fixes** tab. Click **Predict impact** on the rollback first.

> "Before I decide anything: what happens if I do this? 45 seconds of
> disruption, two downstream services affected, and it reverts any bug fixes in
> the current revision. *Then* I decide."

Click **Approve & run**.

> "Nothing executed until a named human approved it. This is dry-run, so it logs
> the exact `kubectl rollout undo` rather than applying it — but the gate is
> real: the executor refuses any action that isn't in approved state. It's not a
> UI check."

### 3:30 — Postmortem in one click (45s)

Back to the incident feed → **Postmortem**.

> "Timeline, root cause, contributing factors, detection latency, lessons
> learned, and assignable action items with priorities. The thing everyone
> writes at 9 AM the next morning — generated from the evidence that was already
> collected."

Scroll to **Action Items**, then hit **Download .md**.

Optionally hit **Runbook** in the analysis panel:

> "And it converts the investigation into a reusable runbook with real commands,
> so the next person doesn't start from zero."

### 4:15 — Audit + the reliability story (45s)

**Audit** tab.

> "Every question, every piece of reasoning, every approval, every result —
> append-only, with the approver's name."

Then switch the scenario dropdown to **cart-imagepull** and ask
**"What is broken and why?"**

> "Completely different failure class — ImagePullBackOff, 89% confidence, and it
> correctly proposes a rollback rather than more memory. And this whole demo just
> ran with no LLM key and no Kubernetes cluster: the rule engine and the
> scenario simulator carry it. Add a cluster and it reads live pods; add a key
> and the same pipeline gets better prose. It degrades, it doesn't break."

---

## Backup answers

| Question | Answer |
| --- | --- |
| *Is the LLM making up the confidences?* | No. `services/hypotheses.py` scores rule patterns deterministically; the LLM refines that baseline and its evidence citations are validated against the real id set — invented ids are dropped. |
| *Would this actually touch my cluster?* | Only through the approval gate, and only with `DRY_RUN_ACTIONS=false`. `ActionExecutor.execute` returns FAILED for anything not `approved`. |
| *What if Prometheus is down?* | Each source resolves independently at startup, and a failing read falls back per-request. Live cluster + simulated metrics is a valid state. |
| *Does it work on a real cluster?* | `./scripts/setup-cluster.sh` then `./scripts/chaos.sh oom` injects a genuine OOMKill cascade in kind; the copilot reads it through the Kubernetes API. |
| *Why not just an LLM with tools?* | Because you cannot ship an on-call tool whose floor is "the model felt like it". The rule engine is the floor; the LLM is the ceiling. |

## If something goes wrong

- UI shows a connection error → backend isn't up: `docker compose logs backend`
- Empty incident feed → hit **Refresh**, or `POST /api/incidents/scan`
- Want a guaranteed-clean run → `DATA_SOURCE_MODE=simulated` and restart
- Fall back to the terminal → `./scripts/demo.sh` walks the same story via curl
