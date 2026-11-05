#!/usr/bin/env bash
# Create the local lab: kind cluster, kube-prometheus-stack, demo app, rules, aiops.
set -euo pipefail

CLUSTER="${CLUSTER:-open-ops-lab}"
KPS_VERSION="${KPS_VERSION:-}"   # empty = latest chart; pin for reproducibility
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"

for tool in docker kind kubectl helm; do
  command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done
docker info >/dev/null 2>&1 || { echo "docker daemon not reachable" >&2; exit 1; }

if kind get clusters | grep -qx "$CLUSTER"; then
  echo "kind cluster $CLUSTER already exists, reusing"
else
  kind create cluster --name "$CLUSTER" --config "$HERE/kind-config.yaml"
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null

echo "==> building and loading aiops image"
docker build -q -t aiops:dev "$ROOT/aiops"
kind load docker-image aiops:dev --name "$CLUSTER"

echo "==> installing kube-prometheus-stack"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  ${KPS_VERSION:+--version "$KPS_VERSION"} \
  -f "$HERE/values-kps.yaml" --wait --timeout 10m

echo "==> deploying demo app, aiops, rules, dashboard"
kubectl apply -f "$HERE/manifests/demo-app.yaml"
kubectl apply -f "$HERE/manifests/aiops.yaml" -f "$HERE/manifests/rules.yaml" -f "$HERE/manifests/dashboard.yaml"
kubectl -n lab rollout status deploy/demo-app deploy/aiops --timeout=3m

cat <<MSG

Lab is up (context kind-$CLUSTER).
  Grafana:      kubectl -n monitoring port-forward svc/kps-grafana 3000:80   (admin / admin)
  Prometheus:   kubectl -n monitoring port-forward svc/kps-prometheus 9090
  aiops:        kubectl -n lab port-forward svc/aiops 8080   then GET /incidents
Break it:       local/misbehave.sh on     (restore: local/misbehave.sh off)
Tear down:      local/down.sh
MSG
