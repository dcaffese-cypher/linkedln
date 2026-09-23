# Architecture and status: central observability

Unified document: stack architecture, risks, implemented improvements, and current cluster status (namespace `observability`).

Repository: [observability-security-stack](https://github.com/dcaffese-cypher/observability-security-stack) (`charts/observability-central`, `gitops/`, `docs/`).

---

## 1. Current architecture

```
                    ┌──────────────────────────────────────────────────────────────────┐
                    │                    CLUSTER (observability namespace)               │
                    │                                                                    │
  Edge agents ──────►  Envoy Gateway (Gateway API)                                      │
  (OTLP HTTPS)      │  otel.yourdomain.tld:443 ──► OTel Collector (deploy) ─┬──► Victoria Metrics Single (8428)
                    │                                       OTel Collector (daemonset)│
                    │                                                                └──► Victoria Logs Single/Cluster (9428)
                    │                                                                              ▲
  Users             │  grafana.yourdomain.tld:443 ──► Grafana (1 pod) ───────┬────────────┤
                    │                                                                │             │
                    │  Prometheus (1 pod, 20Gi) ◄── scrapes k8s + SNMP + OTel      ▼             ▼
                    │                                                         Victoria Metrics  Victoria Logs
                    │                                                           (9090 / 8428)     (9428)
                    └──────────────────────────────────────────────────────────────────┘

  k8s_cluster metrics ──► OTel Collector ──► filter/archive-1 (argocd ns) ──► kpi-archive-1
```

**Data flows:**
- **Metrics (scrape):** Prometheus scrapes cluster targets + SNMP (Cumulus) → Prometheus only (pending migration to vmagent).
- **Metrics (OTel):** Agents/Edge clusters → OTel Collector → Victoria Metrics. Grafana queries VM (and Prometheus).
- **Metrics (archive):** k8s_cluster receiver → filter argocd namespace → kpi-archive-1 (platform-team MR#10 pattern).
- **Logs:** Edge clusters (OTel daemonset) → OTel gateway → Victoria Logs. Grafana queries Victoria Logs.

**OTel Collector:** deployed via official `opentelemetry-collector` Helm chart (v0.147.1, app v0.131.0).
- `clusterMetrics` preset: k8s_cluster receiver + RBAC managed by the chart.
- 1 replica (required by clusterMetrics preset to avoid duplicate cluster metrics).
- Service name: `otel-collector-chart` (ports 4317 gRPC, 4318 HTTP, 8888 metrics).

**Ownership model (Option B):**
- `k8s-infra`: Gateway, listeners, certificates.
- `observability` chart: HTTPRoutes, all application resources.

---

## 2. Risks and limitations

| Aspect | Situation |
|--------|-----------|
| **SPOF** | Prometheus, Victoria Metrics, Victoria Logs and Grafana at 1 replica (single mode); node/pod failure implies temporary loss of service or data. |
| **OTel single replica** | clusterMetrics preset requires replicaCount=1; OTLP ingestion HA relies on Envoy Gateway load balancing. |
| **Concentration on assembly cluster** | Prometheus, Victoria Metrics, Victoria Logs and part of the platform (ArgoCD, Envoy Gateway, Vault) on the assembly cluster. |
| **Storage** | One PV per component; no replication across nodes. VM and VL backup strategy via CronJobs (requires S3 credentials secret). |
| **Alertmanager** | Disabled due to cluster service CIDR conflict; Prometheus rules still evaluate. |

---

## 3. Implemented improvements

| Priority | Recommendation | Implementation |
|----------|----------------|-----------------|
| High | OTel official chart | Migrated from custom Deployment to `opentelemetry-collector` subchart v0.147.1. |
| High | k8s_cluster receiver | Enabled via `clusterMetrics` preset; RBAC managed by chart. |
| High | archive-1 pipeline | `metrics/archive-1`: k8s_cluster + filter argocd → kpi-archive-1. |
| High | Grafana admin secret | Created by Grafana subchart; no credentials in repo. |
| Medium | Grafana PDB | PDB minAvailable 1. |
| Medium | Alertmanager | Disabled until CIDR is resolved; documented. |
| Medium | Edge health monitoring | Blackbox exporter probing grafana.yourdomain.tld and otel.yourdomain.tld (TLS + availability). |
| Low | VM backup | CronJobs prepared (disabled); aligned with platform-team kpi-archive-1 pattern. |
| Other | Routing / TLS ownership | Gateway listeners + certs in `k8s-infra`; chart owns only HTTPRoute resources (Option B). |
| Other | Dashboard size | Grafana dashboard JSONs applied via kubectl (outside Helm release) to stay under 1MB secret limit. |

---

## 4. Reference checklist (namespace `observability`)

Use after install or upgrade; adjust expectations if you enabled `values-production.yaml` (Victoria Logs cluster, Prometheus HA).

### 4.1 Expected workloads

| Component | Lab default | Production overlay notes |
|-----------|-------------|---------------------------|
| Grafana | 1 Deployment | PDB `minAvailable: 1` when configured |
| Prometheus (kube-prometheus-stack) | 1 replica | 2 replicas with `values-production.yaml` |
| OTel gateway (`otel-deploy`) | 1 replica | Often 1 when `clusterMetrics` preset is on; scale OTel/HPA when safe |
| OTel DaemonSet | 1 pod/node | Container logs + node/kubelet metrics |
| Victoria Metrics | Single | Optional cluster subchart for HA |
| Victoria Logs | Single | Cluster (`vl-insert` / `vl-select` / `vl-storage`) in production overlay |
| Blackbox Exporter | 1 | Probes public Grafana/OTel routes when configured |
| kube-state-metrics / node-exporter | per chart | From kube-prometheus-stack |

### 4.2 Validation commands

```bash
kubectl get pods -n observability
kubectl get httproute -n observability
kubectl get pvc -n observability
```

See **`docs/operations/runbooks/runbook-post-deploy-checks.md`** for datasource tests (Prometheus, Victoria Metrics, Victoria Logs).

### 4.3 Helm release layout

| Release / alias | Purpose |
|-----------------|---------|
| `observability-central` | Umbrella chart: Grafana, Prometheus, VM, VL, blackbox, HTTPRoutes |
| `otel-deploy` | OTel gateway (Deployment) |
| `otel-daemonset` | OTel per-node collectors |

Pending optional work: enable Alertmanager when cluster service CIDR conflicts are resolved (Prometheus rules still evaluate; Grafana Alerting is the primary path today).
