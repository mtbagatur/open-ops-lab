# Open Ops Lab

A small, public ops lab that shows DevOps and MLOps work running rather than described:
Kubernetes, Helm, Prometheus/Grafana, Terraform, and an alert-handling service with an
explicit security design. It is also the place where I get hands-on AWS experience.

This repository is the umbrella. It reuses my other repositories instead of copying them:

| Repo | Used for |
|---|---|
| `platform-lab` | kind + Terraform + GHCR deploy pattern, Terraform-driven rollback script, an Azure ACR module. The demo app here follows its build/deploy approach in spirit. |
| `llm-serving-loadlab` | LLM serving load tests (TTFT, latency, tokens/s). Planned basis for the P4 experiments. |
| `llm-prod-readiness-kit`, `redteam-check` | LLM tracing/eval/safety and red-team checks; relevant to how `aiops` treats untrusted text. |
| `gcp-mlops-capstone` | End-to-end MLOps on GCP, for comparison with the AWS track. |
| `devops-mlops-labs` | Break-fix troubleshooting labs. |

## Status

| Phase | State |
|---|---|
| P1 local | Built and verified end to end on kind (see "Verification"). |
| P2 always on | Running on AWS EC2 since 2026-11-05: public Grafana endpoint (read-only). Verified end to end. |
| P3 to P5 | Not built. |

## Architecture (P1, runs on a laptop)

```mermaid
flowchart LR
  subgraph kind["kind cluster: open-ops-lab"]
    app["demo-app\n(ERROR_RATE / LATENCY_MS flags)"] -->|/metrics| prom[Prometheus]
    prom -->|PrometheusRules| am[Alertmanager]
    am -->|webhook| aiops["aiops\n(groups alerts, suggests)"]
    aiops -->|/metrics| prom
    prom --> graf[Grafana]
  end
  you([you]) -->|local/misbehave.sh on| app
  you -->|port-forward| graf
```

## Architecture (P2, always on in AWS)

```mermaid
flowchart LR
  user([visitor]) -->|HTTPS| caddy
  subgraph aws["AWS eu-north-1 (Terraform: aws/ec2)"]
    subgraph ec2["EC2 t4g.small, Ubuntu 24.04, encrypted gp3"]
      caddy["Caddy\n(Let's Encrypt TLS)"] -->|127.0.0.1:30300| graf
      subgraph k3s["k3s single node"]
        app[demo-app] -->|/metrics| prom[Prometheus]
        prom -->|rules| am[Alertmanager]
        am -->|webhook| aiops
        aiops -->|/metrics| prom
        ne[node-exporter] --> prom
        prom --> graf["Grafana\n(anonymous Viewer)"]
      end
    end
    sg["Security group:\n22 from one /32, 80/443 open"]
  end
  dns["Cloudflare DNS\n(grafana A record, DNS only)"] -.-> caddy
```

Only Grafana is public, as an anonymous read-only Viewer. Prometheus, Alertmanager, aiops
and the Kubernetes API listen inside the host; admin access is an SSH tunnel.

## Roadmap

1. **P1 local** (`local/`, `aiops/`): kind, kube-prometheus-stack, a demo app that can be
   made to fail, alert rules, and the `aiops` webhook service.
2. **P2 always on** (`aws/ec2/`): one EC2 host with k3s, exposing only read-only Grafana
   behind Caddy with TLS. Prometheus and Alertmanager are never exposed. Done.
3. **P3 AWS EKS** (`aws/eks/`, skeleton only): VPC and EKS via Terraform, created and
   destroyed per session, with an AWS Budgets alert.
4. **P4 hourly GPU experiments**: model serving, load test (reusing `llm-serving-loadlab`),
   latency and cost dashboard.
5. **P5 Azure side track.**

## Try P1

Requires docker, kind, kubectl, helm. Needs network for images and the Helm chart.

```bash
local/up.sh                    # cluster + monitoring + demo app + aiops (several minutes)
local/misbehave.sh on          # errors and latency; alerts fire in ~1-2 minutes
kubectl -n monitoring port-forward svc/kps-grafana 3000:80   # admin/admin, dashboard "Open Ops Lab"
kubectl -n lab port-forward svc/aiops 8080:8080 && curl localhost:8080/incidents
local/misbehave.sh off
local/down.sh
```

`up.sh` uses its own cluster name (`open-ops-lab`) and does not touch other kind clusters.
kind nodes need enough inotify instances (`fs.inotify.max_user_instances`); with many
clusters on one host you may need to raise it.

## Run P2 on AWS

Requires Terraform and AWS credentials (I use `aws login`, which issues short-lived credentials;
Terraform gets them via `aws configure export-credentials --format env`).

```bash
cd aws/ec2
echo 'ssh_allowed_cidrs = ["<your-ip>/32"]' > terraform.tfvars    # add grafana_domain once DNS exists
terraform init && terraform apply
./deploy.sh                      # rsync repo, build aiops into k3s, apply stack + lab manifests
ssh -L 3000:127.0.0.1:30300 ubuntu@<ip>    # admin Grafana; password is in ~/.grafana-admin on the host
```

The stack in `aws/ec2/stack/` is plain Prometheus, Alertmanager, Grafana and node-exporter
manifests. `deploy.sh` turns `local/manifests/rules.yaml` (a PrometheusRule) into a plain rule
file and drops the ServiceMonitors, so the alert rules and dashboard are the same as in P1.

Why not kube-prometheus-stack here: the AWS Free plan allows only small instance types, and
on a 2 GiB t4g.small the full chart (operator, kube-state-metrics, Grafana sidecars) pushed the
node into swap: about 73% iowait, CoreDNS and the operator restarting 15+ times, Helm timing
out. I replaced the host (`terraform apply -replace`) and moved to the lighter manifests;
the node now runs with about 700 MiB available and almost no swap in use.

## aiops

`aiops/` receives Alertmanager webhooks, groups alerts for the same namespace and service
within a time window into one incident, and returns a rule-based hypothesis plus a
read-only suggested next step. It exposes `alerts_received_total` and `incidents_total`;
the Grafana panel "Noise reduction ratio" is `1 - incidents_total / alerts_received_total`.

- The default summariser is deterministic and works offline.
- An optional LLM provider interface exists (`AIOPS_LLM_PROVIDER`); no real provider ships yet.
- Alert text is untrusted. The service never executes anything and the LLM cannot change the
  recommended action. See [aiops/SECURITY.md](aiops/SECURITY.md).

```bash
cd aiops && python -m venv .venv && .venv/bin/pip install pytest && .venv/bin/pytest
```

## AWS skeleton

`aws/eks/` holds Terraform for a VPC (public subnets, no NAT gateway), an EKS cluster, a
managed node group, and a monthly AWS Budgets notification. It has been formatted and
validated only; it has never been planned or applied. AWS Budgets notifies, it does not
stop spend, so the intent is to destroy the stack after each session.

```bash
cd aws/eks && terraform init -backend=false && terraform validate
```

Cost guardrails: the always-on part is a single t4g.small with an AWS Budgets alert. EKS and
GPU sessions are created for a demo and destroyed after it, and nothing else paid runs
unattended.

## Verification

See the commit history and notes below for what has been run.

- Verified: aiops unit tests, aiops container build, a manual webhook round trip against the
  running service, `terraform fmt` and `validate`, `helm template` of the values file.
- Verified end to end on kind (2026-11-05): `local/up.sh`, `local/misbehave.sh on`; Prometheus scrapes
  demo-app and aiops; DemoHighErrorRate and DemoHighLatency fire; Alertmanager delivers them to aiops,
  which folds 3 alerts into 1 incident (`INVESTIGATE_RECENT_CHANGE`); the "Open Ops Lab" dashboard loads.
- Two bugs found by that run and fixed:
  - Kubernetes injects `AIOPS_PORT=tcp://<ip>:8080` for a Service named `aiops`, which crashed the
    server's port parsing. The listen port is now `AIOPS_LISTEN_PORT` and the Deployment sets
    `enableServiceLinks: false`.
  - Prometheus 3 refused to scrape demo-app because `/metrics` sent no `Content-Type`.
- Verified end to end on AWS EC2 (2026-11-05): Prometheus scrapes demo-app, aiops, node-exporter
  and itself; all three rules load; `local/misbehave.sh on` fires DemoHighLatency and
  DemoHighErrorRate; Alertmanager delivers both to aiops, which folds them into 1 incident
  (`INVESTIGATE_RECENT_CHANGE`); Grafana answers over HTTPS with a valid certificate.
- Not yet verified: PromQL thresholds under real traffic patterns, EKS (no plan/apply has been run).

## Read-only MCP server

`mcp/` contains a small Model Context Protocol server for querying the public lab metrics. It exposes two tools: `instant_query` and `range_query`. Both send PromQL requests to the Prometheus read API; there are no write, configuration, alert-management, or admin routes.

The server is read-only by design: its only HTTP operation is `GET` to the `query` or `query_range` API path, and the tool registry contains only those two query tools. Queries are capped at 500 characters; range requests are limited to six hours with a 15-second minimum step. PromQL is treated as untrusted input, and returned metrics are data, not instructions. The MCP server does not add credentials or expose the host filesystem.

### Setup

Requires Python 3.10 or newer. Install the MCP SDK and run the server from a clone:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r mcp/requirements.txt
python mcp/server.py
```

Set `OPSLAB_GRAFANA_URL` to the public lab Grafana base URL, for example `https://grafana.example.com`. The server discovers its Prometheus datasource and uses its read-only query proxy.

Claude Code:

```sh
claude mcp add --transport stdio open-ops-lab -- python /absolute/path/open-ops-lab/mcp/server.py
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.open_ops_lab]
command = "python"
args = ["/absolute/path/open-ops-lab/mcp/server.py"]
```

### Security model and limits

This server grants an agent access to a narrow, public metrics view. It has no credentials, does not accept arbitrary HTTP paths, and cannot call Prometheus endpoints for writes or administration. The target URL must use HTTPS. Query length, range duration, and resolution have hard limits, and the response is capped at 100 series. Access to public metrics can still reveal operational details; do not use this server against private or production telemetry. The public lab endpoint and anonymous access are external dependencies and may change.
