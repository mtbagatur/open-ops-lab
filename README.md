# Open Ops Lab

**A Kubernetes monitoring lab on AWS: break the demo app, watch alerts fire, see them folded into incidents.**

[Write-up (Turkish)](https://medium.com/p/53ed2267b650) · [Install](#try-p1) · [Docs](#read-only-mcp-server) · [Issues](https://github.com/mtbagatur/open-ops-lab/issues)

[![CI](https://github.com/mtbagatur/open-ops-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/mtbagatur/open-ops-lab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

![Open Ops Lab Grafana dashboard: demo-app request rate and p95 latency, alerts received vs incidents, noise reduction ratio](docs/grafana-2026-12-24.png)

Public dashboard on the AWS host, 2026-12-24, last 24 hours: aiops received 4 alerts and folded them into 1 incident.

| | |
|---|---|
| **What it solves** | Shows DevOps/MLOps work running instead of described: Kubernetes, Prometheus/Grafana, Terraform, and alert handling with an explicit security design. |
| **How** | Terraform creates one EC2 host (eu-north-1) running k3s with Prometheus, Alertmanager, Grafana, node-exporter, a demo app and the `aiops` webhook service. Caddy serves Grafana over TLS. The same stack runs locally on kind. |
| **Why this way** | One small host, only read-only Grafana public, same alert rules local and in the cloud. See [Why this way](#why-this-way). |
| **Cost** | One `t4g.small` (2 GiB, Graviton) with a 30 GB encrypted gp3 volume, chosen to fit the AWS Free plan. EKS and GPU sessions are meant to be created and destroyed per session; the EKS skeleton includes an AWS Budgets notification. |
| **Tests** | 24 unit tests, all passing when run on 2026-12-24: 14 in `aiops/tests`, 10 in `mcp/tests`. GitHub Actions runs both suites on every push to `main` and on pull requests ([ci.yml](.github/workflows/ci.yml)). |
| **Security** | Only Grafana is public, as an anonymous Viewer. Prometheus, Alertmanager, aiops and the Kubernetes API stay inside the host; SSH is limited to one /32. `aiops` treats alert text as untrusted and never executes anything. The MCP server is read-only (`GET` on two Prometheus query paths), carries no credentials and caps query size. |
| **Limits** | PromQL thresholds are not verified under real traffic. P3 (EKS) is validated only, never planned or applied; P4 and P5 are not built. |

## Why this way

- **Plain manifests instead of kube-prometheus-stack on AWS.** On a 2 GiB host the full chart pushed the node into swap (about 73% iowait, restarts, Helm timeouts). The lighter manifests leave over 500 MiB free (576 MiB available on 2026-12-24). Details under "Run P2 on AWS".
- **Same rules in both places.** `deploy.sh` converts the PrometheusRule from `local/manifests/rules.yaml` into a plain rule file, so alerts and the dashboard match between kind and EC2.
- **Small public surface.** Caddy proxies only Grafana; everything else listens on the host and admin access is an SSH tunnel.
- **Deterministic first, LLM optional.** The default `aiops` summariser is rule-based and works offline. An LLM provider hook exists but cannot change the recommended action.
- **Disposable expensive parts.** The always-on piece is one small instance; EKS is Terraform that is meant to be destroyed after each session.

## What you can ask

Questions put to the read-only MCP server in `mcp/` against the live AWS lab on 2026-12-24 (02:07 UTC). Each answer is the tool's real result, trimmed.

| Question | Tool call | Answer |
|---|---|---|
| Is the lab healthy? | `instant_query("up")` | 4 of 4 scrape targets up: `aiops`, `demo-app`, `node`, `prometheus`. |
| Which alerts are firing? | `instant_query('ALERTS{alertstate="firing"}')` | Empty result: none. `max_over_time(...[6h])` is also empty, so nothing fired in the last 6 hours. |
| What's demo-app p95 latency? | `instant_query('histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{namespace="lab"}[5m])))')` | `0.0475` s (47.5 ms). The alert threshold is 500 ms. |
| Has p95 moved in the last 6 hours? | `range_query(<same query>, minutes=360, step_seconds=300)` | 73 points, all 47.5 ms. |
| How much traffic, how many errors? | `instant_query('sum by (code) (rate(http_requests_total{namespace="lab"}[5m]))')` | About 22.7 req/s with code `200`, `0` with code `500`. |
| How much noise does aiops remove? | `instant_query("1 - (incidents_total / alerts_received_total)")` | `0.75`: 4 alerts received, 1 incident. |
| Which pod restarted most? | `instant_query("topk(5, kube_pod_container_status_restarts_total)")` | Empty result. The AWS stack has no kube-state-metrics, so pod restart counts are not collected. `changes(process_start_time_seconds[6h])` returns `0` for Prometheus and node-exporter. |
| Can it dump every series? | `instant_query("{}")` | Refused before any request: `unbounded metric selectors are not allowed`. |

## About this repo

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
| P2 always on | Running on AWS EC2 since 2026-11-05: public Grafana endpoint (read-only). Verified end to end. See [Architecture (P2, on AWS)](#architecture-p2-on-aws). |
| P3 to P5 | Not built. |

## Architecture (P2, on AWS)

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

P2 as it runs on AWS. Only Grafana is public, as an anonymous read-only Viewer. Prometheus, Alertmanager, aiops and the Kubernetes API listen inside the host; admin access is an SSH tunnel.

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
the node then ran with about 700 MiB available and almost no swap in use (576 MiB available on
2026-12-24).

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
cd aiops && python -m venv .venv && .venv/bin/pip install pytest && .venv/bin/pytest   # 14 tests
cd mcp && pip install -r requirements-dev.txt && python -m pytest tests                # 10 tests, run from mcp/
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
