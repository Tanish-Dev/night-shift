#!/usr/bin/env bash
# Creates the kind cluster and deploys the demo workloads.
# Optional: the app runs fully in simulated mode without any cluster.
set -euo pipefail

CLUSTER=sre-copilot
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

command -v kind >/dev/null || { echo "kind is not installed"; exit 1; }
command -v kubectl >/dev/null || { echo "kubectl is not installed"; exit 1; }

if kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "==> cluster '$CLUSTER' already exists"
else
  echo "==> creating kind cluster"
  kind create cluster --config "$ROOT/k8s/kind-config.yaml"
fi

kubectl config use-context "kind-$CLUSTER"

echo "==> applying namespaces and workloads"
kubectl apply -f "$ROOT/k8s/namespace.yaml"
kubectl apply -f "$ROOT/k8s/demo-workloads.yaml"

echo "==> waiting for rollouts"
for deploy in frontend checkout cart payments; do
  kubectl -n shop rollout status "deployment/$deploy" --timeout=120s
done

echo
echo "Cluster ready. Set DATA_SOURCE_MODE=auto (the default) and the copilot"
echo "will read live pods, deployments and events from this cluster."
kubectl -n shop get pods -o wide
