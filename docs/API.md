# API reference

Base URL `http://localhost:8000`. Interactive docs at `/docs`.
All application endpoints are under `/api`.

---

## Meta

### `GET /health`
Liveness plus resolved configuration.

```json
{
  "status": "ok",
  "sources": {"cluster": "simulated", "metrics": "simulated",
              "logs": "simulated", "traces": "simulated"},
  "llm": "heuristic",
  "scenario": {"key": "checkout-oom", "title": "checkout OOMKilled after v3.2.0 rollout"},
  "dry_run": true,
  "require_approval": true
}
```

---

## Investigation

### `POST /api/chat`
Runs the full agent workflow and returns a grounded investigation.

```json
{
  "question": "Why is checkout failing?",
  "explanation_level": "technical",
  "history": [{"role": "user", "content": "..."}]
}
```

Response — `investigation` contains `answer`, `confidence`, `signals`,
`evidence`, `timeline`, `hypotheses`, `actions`, `dependency_graph` and `steps`
(the per-node agent trace with durations), plus any `incidents` detected.

```json
{
  "investigation": {
    "id": "inv_5f2c…",
    "service": "checkout",
    "confidence": 0.9,
    "answer": "**Bottom line** — Memory leak introduced by …",
    "hypotheses": [
      {"title": "Memory leak introduced by the most recent checkout rollout",
       "confidence": 0.9, "category": "bad-deploy",
       "supporting_evidence_ids": ["ev_39b6…"],
       "recommended_action_types": ["rollback_deployment", "increase_memory"]}
    ],
    "steps": [{"node": "collect", "detail": "20 pods, 45 series…", "duration_ms": 43}]
  },
  "incidents": [{"id": "inc_…", "title": "checkout pods are being OOMKilled"}]
}
```

### `WS /api/ws/investigate`
Streams the same investigation step by step — used by the war room so each agent
node renders as it completes.

Send: `{"question": "...", "explanation_level": "technical"}`
Receive: `{"type":"started"}` → `{"type":"step","node":"collect","steps":[…],
"signals":[…],"evidence":[…],"timeline":[…],"hypotheses":[…]}` →
`{"type":"complete","investigation":{…}}`

### `GET /api/investigations?limit=25`
### `GET /api/investigations/{id}`
Investigation history.

---

## Cluster & telemetry

| Endpoint | Purpose |
| --- | --- |
| `GET /api/cluster/health` | Dashboard overview: pods, nodes, per-service health, incident stats |
| `GET /api/cluster/snapshot` | Raw pods, deployments, nodes, events |
| `GET /api/cluster/metrics?service=&minutes=60` | Time series |
| `GET /api/cluster/logs?service=&level=error&limit=100` | Log entries |
| `GET /api/cluster/traces?service=&limit=12` | Sampled traces |
| `GET /api/cluster/graph` | Dependency graph with health overlay and failing chain |
| `GET /api/cluster/scenarios` | Active + available simulator scenarios |
| `POST /api/cluster/scenarios` | Switch scenario — `{"key": "payments-latency"}` |

---

## Incidents & reports

| Endpoint | Purpose |
| --- | --- |
| `GET /api/incidents?status=open` | Incident feed, ranked by causality then severity |
| `POST /api/incidents/scan` | Detect against current telemetry and upsert the feed |
| `GET /api/incidents/{id}` | One incident |
| `PATCH /api/incidents/{id}/status` | `{"status": "resolved"}` |
| `POST /api/incidents/{id}/postmortem` | Blameless Markdown review (investigates first if needed) |
| `GET /api/incidents/{id}/postmortem.md` | Same, as a file download |
| `POST /api/incidents/{id}/runbook` | Generate and store a reusable runbook |
| `GET /api/incidents/runbooks/all` | All stored runbooks |

Optional `?investigation_id=inv_…` on the report endpoints reuses an existing
investigation instead of running a new one.

---

## Actions & approval

| Endpoint | Purpose |
| --- | --- |
| `GET /api/actions?status=proposed` | Proposed / historical actions |
| `GET /api/actions/{id}` | One action plus the exact command it would run |
| `POST /api/actions/{id}/approve` | Approve **and execute** |
| `POST /api/actions/{id}/reject` | Reject with a reason |
| `POST /api/actions/impact` | Predict impact before deciding |

### Approve

```json
{"approver": "tanish", "reason": "confirmed leak in 3.2.0", "dry_run": true}
```

```json
{
  "action": {"id": "act_…", "type": "rollback_deployment", "status": "succeeded",
             "risk": "medium", "requires_approval": true},
  "command": "kubectl -n shop rollout undo deployment/checkout",
  "result": "[dry-run] would execute: kubectl -n shop rollout undo deployment/checkout"
}
```

Approving an action that is not in `proposed` state returns **409**. Execution is
impossible without an approval transition — enforced in `ActionExecutor`, not in
the UI.

### Impact prediction

```json
{"action_type": "rollback_deployment", "service": "checkout"}
```

```json
{
  "summary": "Rollback Deployment on checkout (2/4 replicas ready). …",
  "downstream_services": ["frontend", "api-gateway"],
  "estimated_downtime_seconds": 45,
  "risk": "medium",
  "side_effects": ["Rolling update keeps 1 replica(s) serving; …",
                   "Any bug fixes shipped in the current revision are also reverted."],
  "confidence": 0.85
}
```

**Action types:** `restart_deployment`, `rollback_deployment`,
`scale_deployment`, `increase_memory`, `delete_pod`, `drain_node`.

**Status machine:** `proposed → approved → executing → succeeded | failed`,
or `proposed → rejected`.

---

## Audit

### `GET /api/audit?limit=100&event=action.approved`

```json
{"records": [{
  "timestamp": "2026-07-25T09:20:14Z",
  "actor": "tanish", "event": "action.executed",
  "action_type": "rollback_deployment", "target": "shop/checkout",
  "approver": "tanish",
  "result": "[dry-run] would execute: kubectl -n shop rollout undo deployment/checkout",
  "evidence_ids": ["ev_39b6…"]
}]}
```

Events: `investigation.completed`, `action.approved`, `action.executed`,
`action.rejected`, `incident.status_changed`, `postmortem.generated`,
`runbook.generated`.
