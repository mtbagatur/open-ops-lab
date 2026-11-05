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
| P1 local | Built. Not yet verified end to end (see "Verification"). |
| P2 to P5 | Not built. |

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
2. **P2 always-on VPS**: a small server exposing only Grafana (read-only, anonymous viewer)
   and a status page behind Caddy with TLS. Prometheus and Alertmanager are never exposed.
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

Cost notes: [docs/costs.md](docs/costs.md).

## Verification

See the commit history and notes below for what has been run.

- Verified: aiops unit tests, aiops container build, a manual webhook round trip against the
  running service, `terraform fmt` and `validate`, `helm template` of the values file.
- Not yet verified: `local/up.sh` end to end, alert rules firing, the Grafana dashboard.
