#!/usr/bin/env bash
# Injects a real failure into the kind cluster so the copilot has something to
# investigate. Each mode mirrors one of the built-in simulated scenarios.
set -euo pipefail

NS=shop
MODE="${1:-oom}"

usage() {
  cat <<USAGE
usage: chaos.sh <mode>

  oom         shrink the checkout memory limit -> OOMKilled -> CrashLoopBackOff
  imagepull   roll cart out to a tag that does not exist -> ImagePullBackOff
  cpu         saturate payments CPU -> latency spike
  scale-down  cut checkout to 1 replica -> capacity shortfall
  heal        restore every deployment to its healthy baseline
USAGE
}

case "$MODE" in
  oom)
    echo "==> shrinking checkout memory limit to 24Mi"
    kubectl -n $NS set resources deployment/checkout \
      --limits=memory=24Mi --requests=memory=16Mi
    kubectl -n $NS rollout status deployment/checkout --timeout=60s || true
    echo "checkout should now be OOMKilling. Ask the copilot: 'Why is checkout failing?'"
    ;;
  imagepull)
    echo "==> rolling cart to a non-existent tag"
    kubectl -n $NS set image deployment/cart cart=shop/cart:9.9.9-does-not-exist
    echo "cart should now be in ImagePullBackOff."
    ;;
  cpu)
    echo "==> saturating payments CPU"
    kubectl -n $NS set resources deployment/payments --limits=cpu=50m
    kubectl -n $NS rollout status deployment/payments --timeout=60s || true
    ;;
  scale-down)
    echo "==> scaling checkout to 1 replica"
    kubectl -n $NS scale deployment/checkout --replicas=1
    ;;
  heal)
    echo "==> restoring healthy baseline"
    kubectl -n $NS set resources deployment/checkout \
      --limits=memory=512Mi,cpu=500m --requests=memory=128Mi,cpu=100m
    kubectl -n $NS set resources deployment/payments \
      --limits=memory=512Mi,cpu=500m --requests=memory=128Mi,cpu=100m
    kubectl -n $NS set image deployment/cart \
      cart=ghcr.io/nginxinc/nginx-unprivileged:1.27-alpine
    kubectl -n $NS scale deployment/checkout --replicas=4
    for d in frontend checkout cart payments; do
      kubectl -n $NS rollout status "deployment/$d" --timeout=120s || true
    done
    ;;
  *)
    usage; exit 1;;
esac
