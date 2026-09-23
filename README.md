# Observability platform (reference implementation)

Helm charts for a **central hub**, Ansible for agents, and docs/runbooks. **Metrics:** OTLP → **Victoria Metrics**; scrapes → **Prometheus** (PromQL in Grafana). **Logs:** OTLP → **Victoria Logs**. **Ingest contract:** OpenTelemetry Collector gateway (HTTP/gRPC).

| Path | Role |
|------|------|
| **`charts/observability-central`** | Victoria Metrics, Victoria Logs, Prometheus scrapes, Grafana 12, OTel gateway + DaemonSet, blackbox/SNMP |
| **`charts/observability-edge`** | OTel DaemonSet for remote Kubernetes clusters |
| **`charts/project-kpi`** | Optional Victoria Metrics KPI archive → S3 |
| **`playbooks/otel-agent`** | Ansible: OTel agents on Linux VMs and remote K8s |
| **`gitops/`** | Sample Argo CD Application + TLS manifests |
| **`docs/`** | Architecture, multi-cluster, runbooks |
| **`scripts/`** | Lab install helpers + `generate-blackbox-targets.py` |

**Logs:** OTLP → **Victoria Logs** (Kubernetes). Agents only need the OTLP URL.

---

## Repository layout

```
.
├── README.md
├── GETTING_STARTED.md
├── PLACEHOLDERS.md
├── ARCHITECTURE.md
├── RUNBOOK.md
├── charts/
│   ├── observability-central/
│   ├── observability-edge/
│   └── project-kpi/
├── playbooks/
│   └── otel-agent/
├── gitops/
├── docs/
└── scripts/
```

---

## Quick start (lab ≈15 min)

Prerequisites: Kubernetes (k3d/kind/minikube/…), `kubectl`, `helm`, ~**8 GB RAM**, default StorageClass.

```bash
git clone https://github.com/dcaffese-cypher/observability-security-stack.git
cd observability-security-stack
chmod +x scripts/*.sh
./scripts/check-prerequisites.sh

./scripts/create-grafana-secret.sh
./scripts/helm-install-central.sh lab
./scripts/port-forward-ui.sh
# http://localhost:3000  — user admin + the password you set
```

Full guide: **[GETTING_STARTED.md](GETTING_STARTED.md)**.

---

## How telemetry flows

```mermaid
flowchart LR
  subgraph sources["Sources"]
    VM[VM agents / Ansible]
    Edge[observability-edge]
    OTLP[Other OTLP clients]
  end
  subgraph central["observability-central"]
    GW[OTel gateway]
    VMm[(Victoria Metrics)]
    VL[(Victoria Logs)]
    Prom[(Prometheus scrapes)]
    Graf[Grafana]
  end
  VM --> GW
  Edge --> GW
  OTLP --> GW
  GW --> VMm
  GW --> VL
  Prom --> Graf
  VMm --> Graf
  VL --> Graf
```

---

## Helm values

| File | Use |
|------|-----|
| `charts/observability-central/values.yaml` | Production template (placeholders for DNS, OAuth, S3) |
| `values.local.lab.yaml` | Lab: no Gateway API / OAuth / S3 backup / cluster backends |
| `values.local.production.example.yaml` | Copy → `values.local.yaml` and edit |
| `values-production.yaml` | Production overlay: Victoria Logs cluster, Prometheus HA scrapes, OTel scale-out |

Replace tokens before real production: **[PLACEHOLDERS.md](PLACEHOLDERS.md)**.

---

## Documentation

| Audience | Doc |
|----------|-----|
| Architecture | [ARCHITECTURE.md](ARCHITECTURE.md) |
| First install | [GETTING_STARTED.md](GETTING_STARTED.md) |
| Chart details | [charts/observability-central/README.md](charts/observability-central/README.md) |
| Operations | [RUNBOOK.md](RUNBOOK.md) · [docs/](docs/README.md) |
| Cloud team (OTLP only) | [docs/multi-cluster/otel-endpoint-cloud-team.md](docs/multi-cluster/otel-endpoint-cloud-team.md) |
| Victoria Logs alerts | [docs/operations/logs/victoria-logs-alerting.md](docs/operations/logs/victoria-logs-alerting.md) |
| HTTPRoute probes | [docs/operations/runbooks/runbook-httproute-probe-failed.md](docs/operations/runbooks/runbook-httproute-probe-failed.md) |

---

## Security

- Do **not** commit passwords, OAuth secrets, kubeconfigs, or TLS keys.
- Use `inventory.local.ini` / `values.local.yaml` locally for real hosts.
- Maintainers: `scripts/sanitize-for-public.py` before publishing overlays.

---

## License

Configure as appropriate for your organization when publishing or forking.
