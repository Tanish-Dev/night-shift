"""
Tool server for the SRE Copilot agent.

Exposes three tools as simple REST endpoints (fast path for a 6.5-hour build).
If you have extra time, wrap these same three functions with the official MCP
Python SDK (`pip install mcp`) and register them in Docker MCP Toolkit for
stronger "correct and thoughtful use of Docker MCP Gateway" points — the
function bodies below don't need to change, just how they're exposed.
"""
import subprocess
import requests
from flask import Flask, jsonify, request

app = Flask(__name__)

PROMETHEUS_URL = "http://prometheus:9090"
DEMO_CONTAINER_NAME = "sre-copilot-demo-app-1"  # adjust if compose project name differs


@app.route("/tools/query_metrics", methods=["POST"])
def query_metrics():
    """Run a PromQL query against Prometheus and return the result."""
    promql = request.json.get("query", 'rate(checkout_requests_total{status="500"}[1m])')
    resp = requests.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=5)
    return jsonify(resp.json())


@app.route("/tools/get_logs", methods=["POST"])
def get_logs():
    """Tail recent logs from the demo container via the Docker socket."""
    tail = request.json.get("tail", 50)
    try:
        out = subprocess.run(
            ["docker", "logs", "--tail", str(tail), DEMO_CONTAINER_NAME],
            capture_output=True, text=True, timeout=10,
        )
        return jsonify({"logs": (out.stdout + out.stderr).splitlines()})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/tools/propose_remediation", methods=["POST"])
def propose_remediation():
    """
    The agent calls this to REGISTER a proposed fix — it does NOT execute
    anything. The frontend shows this to a human, who must hit /execute
    separately. This is the approval gate the problem statement asks for.
    """
    action = request.json.get("action")
    reason = request.json.get("reason")
    return jsonify({
        "proposed_action": action,
        "reason": reason,
        "requires_approval": True,
    })


@app.route("/tools/execute_remediation", methods=["POST"])
def execute_remediation():
    """Only called after a human clicks 'Approve' in the frontend."""
    action = request.json.get("action")
    if action == "restart_service":
        out = subprocess.run(
            ["docker", "restart", DEMO_CONTAINER_NAME],
            capture_output=True, text=True, timeout=30,
        )
        return jsonify({"executed": True, "action": action, "output": out.stdout + out.stderr})
    if action == "reset_chaos":
        requests.post("http://demo-app:5000/chaos", json={"mode": "healthy"}, timeout=5)
        return jsonify({"executed": True, "action": action})
    return jsonify({"executed": False, "error": f"unknown action '{action}'"}), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6000)
