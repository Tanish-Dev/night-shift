import time
import random
import logging
from flask import Flask, jsonify, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

app = Flask(__name__)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("checkout-service")

REQUEST_COUNT = Counter("checkout_requests_total", "Total requests", ["status"])
REQUEST_LATENCY = Histogram("checkout_request_latency_seconds", "Request latency")

# Chaos state — toggled live during the demo to simulate an incident
STATE = {
    "mode": "healthy",   # healthy | slow | error | leak
}

@app.route("/chaos", methods=["POST"])
def set_chaos():
    mode = request.json.get("mode", "healthy")
    STATE["mode"] = mode
    log.warning(f"CHAOS TOGGLED: mode set to '{mode}'")
    return jsonify({"mode": mode})

@app.route("/chaos", methods=["GET"])
def get_chaos():
    return jsonify(STATE)

@app.route("/checkout", methods=["GET"])
def checkout():
    start = time.time()
    mode = STATE["mode"]

    if mode == "slow":
        delay = random.uniform(2.0, 4.0)
        time.sleep(delay)
        log.info(f"checkout completed slowly in {delay:.2f}s")
        REQUEST_COUNT.labels(status="200").inc()
        REQUEST_LATENCY.observe(time.time() - start)
        return jsonify({"status": "ok", "latency_s": delay})

    if mode == "error":
        if random.random() < 0.7:
            log.error("checkout failed: PaymentGatewayTimeoutError connecting to payments-upstream")
            REQUEST_COUNT.labels(status="500").inc()
            REQUEST_LATENCY.observe(time.time() - start)
            return jsonify({"status": "error", "reason": "payment_gateway_timeout"}), 500

    if mode == "leak":
        # simulate creeping memory usage so container-level metrics show it climbing
        globals().setdefault("_leak", [])
        globals()["_leak"].append(bytearray(5 * 1024 * 1024))  # +5MB per request
        log.warning(f"checkout ok but process memory growing (leak buffer={len(globals()['_leak'])})")

    log.info("checkout completed successfully")
    REQUEST_COUNT.labels(status="200").inc()
    REQUEST_LATENCY.observe(time.time() - start)
    return jsonify({"status": "ok"})

@app.route("/health")
def health():
    return jsonify({"status": "up", "mode": STATE["mode"]})

@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
