#!/usr/bin/env bash
# Ship the lab to the EC2 host and (re)deploy it: aiops image, plain Prometheus/Alertmanager/Grafana, demo app, rules.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
HOST="${HOST:-ubuntu@$(terraform -chdir="$HERE" output -raw public_ip)}"

echo "==> waiting for cloud-init on $HOST"
ssh -o StrictHostKeyChecking=accept-new "$HOST" 'cloud-init status --wait >/dev/null; k3s --version | head -1'

echo "==> syncing repo"
rsync -az --delete --exclude .git --exclude .venv --exclude '.terraform*' --exclude '*.tfstate*' --exclude '*.tfvars' \
  "$ROOT/" "$HOST:open-ops-lab/"

ssh "$HOST" bash -s <<'REMOTE'
set -euo pipefail
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
cd ~/open-ops-lab

echo "==> building aiops image into k3s"
sudo docker build -q -t aiops:dev aiops
sudo docker save aiops:dev | sudo k3s ctr images import - >/dev/null

kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
kubectl create namespace lab --dry-run=client -o yaml | kubectl apply -f -

# Grafana admin password lives only on the host.
[ -f ~/.grafana-admin ] || (umask 077; openssl rand -base64 24 > ~/.grafana-admin)
kubectl -n monitoring create secret generic grafana-admin --from-file=password=$HOME/.grafana-admin \
  --dry-run=client -o yaml | kubectl apply -f -

# No Prometheus operator here: turn the PrometheusRule into a plain rule file and
# drop ServiceMonitors (the scrape config discovers the lab Services instead).
python3 - <<'PY' > /tmp/rules.yaml
import yaml
doc = yaml.safe_load(open("local/manifests/rules.yaml"))
print(yaml.safe_dump({"groups": doc["spec"]["groups"]}, sort_keys=False))
PY
kubectl -n monitoring create configmap prometheus-rules --from-file=lab.yaml=/tmp/rules.yaml \
  --dry-run=client -o yaml | kubectl apply -f -
strip_servicemonitors() {
  python3 -c 'import sys, yaml; print(yaml.safe_dump_all([d for d in yaml.safe_load_all(open(sys.argv[1])) if d and d["kind"] != "ServiceMonitor"], sort_keys=False))' "$1"
}

echo "==> deploying monitoring stack, demo app, aiops, dashboard"
kubectl apply -f aws/ec2/stack/ -f local/manifests/dashboard.yaml
strip_servicemonitors local/manifests/demo-app.yaml | kubectl apply -f -
strip_servicemonitors local/manifests/aiops.yaml | kubectl apply -f -
kubectl -n monitoring rollout status deploy/prometheus deploy/alertmanager deploy/grafana --timeout=5m
kubectl -n lab rollout status deploy/demo-app deploy/aiops --timeout=5m
kubectl get pods -A --no-headers | awk '{print $1"/"$2" "$4}'
free -m | sed -n 1,3p
REMOTE
