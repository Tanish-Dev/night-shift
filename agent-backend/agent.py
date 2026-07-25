import os
import json
import requests
from flask import Flask, request, jsonify
from flask_cors import CORS
import anthropic

app = Flask(__name__)
CORS(app)

client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
TOOLS_URL = "http://mcp-tools:6000/tools"

SYSTEM_PROMPT = """You are an SRE copilot embedded in a live demo environment.
You have tools to query Prometheus metrics and tail container logs for a service
called 'checkout-service'. When asked about system health or incidents:
1. Use query_metrics and get_logs to gather real evidence before answering.
2. Give a short, plain-English diagnosis grounded in what the tools returned.
3. If a fix is warranted, call propose_remediation with an action
   ('restart_service' or 'reset_chaos') and a one-line reason. Do NOT execute
   anything yourself — remediation always requires human approval.
Keep answers concise: 3-5 sentences plus the proposed action if any.
"""

TOOL_SCHEMAS = [
    {
        "name": "query_metrics",
        "description": "Run a PromQL query against Prometheus and return results.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "PromQL expression"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_logs",
        "description": "Tail recent logs from the checkout-service container.",
        "input_schema": {
            "type": "object",
            "properties": {"tail": {"type": "integer", "description": "number of lines"}},
        },
    },
    {
        "name": "propose_remediation",
        "description": "Register a proposed fix for human approval. Does not execute anything.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["restart_service", "reset_chaos"]},
                "reason": {"type": "string"},
            },
            "required": ["action", "reason"],
        },
    },
]


def call_tool(name, tool_input):
    resp = requests.post(f"{TOOLS_URL}/{name}", json=tool_input, timeout=15)
    return resp.json()


@app.route("/ask", methods=["POST"])
def ask():
    question = request.json.get("question", "")
    messages = [{"role": "user", "content": question}]
    proposed_action = None

    for _ in range(5):  # bound the tool-use loop
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=1000,
            system=SYSTEM_PROMPT,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )

        if response.stop_reason != "tool_use":
            final_text = "".join(b.text for b in response.content if b.type == "text")
            return jsonify({"answer": final_text, "proposed_action": proposed_action})

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = call_tool(block.name, block.input)
                if block.name == "propose_remediation":
                    proposed_action = result
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })
        messages.append({"role": "user", "content": tool_results})

    return jsonify({"answer": "Reached tool-use loop limit.", "proposed_action": proposed_action})


@app.route("/approve", methods=["POST"])
def approve():
    action = request.json.get("action")
    resp = requests.post("http://mcp-tools:6000/tools/execute_remediation", json={"action": action}, timeout=30)
    return jsonify(resp.json())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7000)
