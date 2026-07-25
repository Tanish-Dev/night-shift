# SRE Copilot Agent — Problem Statement #10

An LLM agent wired to live metrics and logs for `checkout-service`. It answers
natural-language questions about system state and can propose a remediation
action, which a human must explicitly approve before it executes.

## Quick start

```bash
export ANTHROPIC_API_KEY=sk-ant-...
docker compose up --build
```

Then open **http://localhost:8090**.

- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (add Prometheus as a data source, point at `http://prometheus:9090`)
- Demo service directly: http://localhost:5000/health

## Demo script

1. Click **"Payment errors"** to push `checkout-service` into a failure mode.
2. Wait ~15s for a few requests to hit it (or hit `http://localhost:5000/checkout`
   a few times yourself / add a tiny loop script).
3. Ask the copilot: *"why is checkout failing right now?"*
4. It queries Prometheus + tails logs, diagnoses the payment gateway timeout,
   and proposes `restart_service` (or you can steer it toward `reset_chaos`).
5. Click **Approve & Execute** — watch it actually restart the container / clear
   the chaos state, then ask again to show it's healthy.

Repeat with **"Slow responses"** and **"Memory leak"** for two more diagnosis
storylines without touching any code.

## Ground-rule compliance

- **Docker product(s):** Docker Compose orchestrates all 6 services; Docker
  socket is used directly by the tool server for real remediation actions
  (restart). If time allows, swap the REST tool server for an actual **Docker
  MCP Toolkit** server (see note in `mcp-tools/server.py`) for a stronger
  "correct and thoughtful use" story with judges from Docker Community Pune.
- **AI agent framework:** the tool-calling loop in `agent-backend/agent.py`
  (Claude + tool_use) satisfies the second requirement on its own.
- **Observability bonus:** Prometheus (CNCF graduated) + cAdvisor + Grafana
  give the agent real signal to reason over, not mocked data — this is what
  makes the "depth of automation/resilience thinking" answer credible.

## What's a stub vs. real

- Metrics and logs are **real** — Prometheus actually scrapes the demo app,
  and `get_logs` actually reads `docker logs`.
- Tracing is **not implemented** — if you have spare time, adding basic
  request-ID correlation between the log lines would strengthen the
  "logs/traces" part of the problem statement, but it's not required to have
  a working demo.
- `execute_remediation` really does call `docker restart` / reset the chaos
  flag — nothing here is faked for the demo.

## If Claude's agent loop is flaky under time pressure

Tighten `SYSTEM_PROMPT` in `agent-backend/agent.py` to be more directive about
*which* tool to call for which kind of question, or hardcode a small
few-shot example in the system prompt showing one full question → tool
calls → answer cycle. That fixes 90% of "the agent didn't call a tool" issues.
