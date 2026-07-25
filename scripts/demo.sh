#!/usr/bin/env bash
# Drives the full demo against the running API — useful as a dry run before
# presenting, and as an end-to-end smoke test.
set -euo pipefail

API="${API:-http://localhost:8000}"
jqq() { command -v jq >/dev/null && jq "$@" || cat; }

step() { echo; echo "── $* ──"; }

step "1. Health posture"
curl -sS "$API/api/cluster/health" \
  | jqq '{pods: "\(.ready_pods)/\(.total_pods)", unhealthy: .unhealthy_pods,
          llm: .llm_provider, sources: .sources, scenario: .scenario.key}'

step "2. Incident detection"
curl -sS -X POST "$API/api/incidents/scan" \
  | jqq '.incidents[] | {severity, title, status}'

step "3. Natural-language investigation"
INV=$(curl -sS -X POST "$API/api/chat" -H 'Content-Type: application/json' \
  -d '{"question":"Why is checkout failing?","explanation_level":"technical"}')
echo "$INV" | jqq '.investigation | {service, confidence,
  hypotheses: [.hypotheses[] | {confidence, title}],
  evidence_count: (.evidence | length),
  timeline_count: (.timeline | length)}'

step "4. Impact prediction (before any change)"
curl -sS -X POST "$API/api/actions/impact" -H 'Content-Type: application/json' \
  -d '{"action_type":"rollback_deployment","service":"checkout"}' \
  | jqq '{risk, downtime: .estimated_downtime_seconds, downstream: .downstream_services}'

step "5. Approval workflow"
ACTION=$(echo "$INV" | jqq -r '.investigation.actions[0].id')
curl -sS -X POST "$API/api/actions/$ACTION/approve" \
  -H 'Content-Type: application/json' \
  -d '{"approver":"demo-operator","reason":"live demo"}' \
  | jqq '{status: .action.status, command, result}'

step "6. Postmortem"
INCIDENT=$(curl -sS "$API/api/incidents" | jqq -r '.incidents[0].id')
curl -sS -X POST "$API/api/incidents/$INCIDENT/postmortem" \
  | jqq -r '.markdown' | head -35

step "7. Audit trail"
curl -sS "$API/api/audit?limit=8" \
  | jqq '.records[] | {timestamp, event, approver, result}'

echo; echo "Demo complete."
