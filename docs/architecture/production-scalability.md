# Production scalability – observability stack

Production-oriented scaling for **observability-central**: **Victoria Metrics**, **Victoria Logs**, **OpenTelemetry Collector**, and **Prometheus** (scrape / PromQL path). Merge **`values-production.yaml`** with **`values.yaml`** when you need HA scrapes, Victoria Logs cluster mode, and higher OTel gateway capacity.

---

## 1. Victoria Metrics – OTLP metrics backend

**Official reference:** [VictoriaMetrics Helm charts](https://docs.victoriametrics.com/helm/victoriametrics/)

| Mode | Chart dependency | Typical use |
|------|------------------|-------------|
| **Single** | `victoria-metrics-single` (default in `values.yaml`) | Lab, small clusters, proof of concept |
| **Cluster** | `victoria-metrics-cluster` | Production HA and horizontal scale (enable via values overlay) |

**OTel path:** The gateway (`otel-deploy`) exports OTLP metrics to Victoria Metrics. Grafana uses the Victoria Metrics datasource for those series.

**Backups:** Optional CronJobs (`vmBackup`, `vmBackupCluster`) push snapshots to S3-compatible storage. Configure credentials via Kubernetes secrets, not values in Git.

**Migration single → cluster:** Plan a cutover (dual-write or maintenance window). Storage layout and service names change; update Grafana datasources and OTel exporter endpoints accordingly.

---

## 2. Victoria Logs – OTLP logs backend

**Official reference:** [VictoriaLogs Helm charts](https://docs.victoriametrics.com/victorialogs/)

| Mode | Chart dependency | Typical use |
|------|------------------|-------------|
| **Single** | `victoria-logs-single` (default in `values.yaml`) | Lab and dev |
| **Cluster** | `victoria-logs-cluster` (`vl-insert`, `vl-select`, `vl-storage`) | Production volume and HA |

**What `values-production.yaml` does for logs:**

- Disables `victoria-logs-single`
- Enables `victoria-logs-cluster`
- Points OTel `otlphttp/victorialogs` exporters at `vl-insert` (`…/insert/opentelemetry/v1/logs`)
- Adds Grafana datasource URL for `vl-select` (query path)

**OTel batching:** Keep log batches modest so inserts stay stable under backpressure (see workspace conventions for OTLP → log store sizing).

**Backups:** `vlBackupCluster` CronJob (when enabled) targets cluster storage; requires S3 credentials secret.

---

## 3. Prometheus – scrape HA (kube-prometheus-stack)

Prometheus in this chart is **not** the long-term store for OTLP metrics; it **scrapes** Kubernetes targets, blackbox probes, SNMP, and federated edge jobs. Grafana queries Prometheus alongside Victoria Metrics.

**Official reference:** [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack)

| Setting | Lab (`values.yaml`) | Production overlay |
|---------|---------------------|--------------------|
| `prometheusSpec.replicas` | 1 | **2** in `values-production.yaml` |

Two replicas improve availability during upgrades and node loss. Tune retention and PVC size per cluster. Optional future path: vmagent remote-write to Victoria Metrics cluster (not required for the default chart layout).

---

## 4. OTel Collector – gateway scaling

**Official reference:** [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/) · [opentelemetry-helm-charts](https://github.com/open-telemetry/opentelemetry-helm-charts)

The **gateway** Deployment (`otel-deploy`) accepts external OTLP (HTTP/gRPC). Edge clusters and VM agents send here; processors route metrics to Victoria Metrics and logs to Victoria Logs.

**Deployment note:** The `clusterMetrics` preset on the gateway often requires **replicaCount: 1** to avoid duplicate cluster-level metrics. External HA is usually **Envoy Gateway / load balancer** in front of a single gateway replica, or a deliberate multi-replica design without duplicate cluster receivers.

**What `values-production.yaml` does for OTel:**

- `otelCollector.replicas: 2` (when not constrained by clusterMetrics)
- HPA: `minReplicas: 2`, `maxReplicas: 10`, `targetCPUUtilizationPercentage: 70`

The **DaemonSet** (`otel-daemonset`) scales with nodes; adjust resource limits if log volume grows.

---

## 5. Deploying with production overrides

From the chart directory:

```bash
helm dependency update
helm upgrade --install observability-central . -n observability --create-namespace \
  -f values.yaml -f values-production.yaml
```

| Profile | Values files | Result |
|---------|--------------|--------|
| **Lab / demo** | `values.yaml` only (+ optional `values.local.lab.yaml`) | VM single, VL single, Prometheus 1 replica, base OTel |
| **Production** | `values.yaml` + `values-production.yaml` | VL cluster, Prometheus 2 replicas, OTel scale-out, production backup hooks |

Ensure the cluster has enough CPU, memory, and storage classes for Victoria Logs cluster PVCs and Prometheus retention.

---

## 6. Related documents

- `ARCHITECTURE.md` (repo root) — component roles and data flow
- `charts/observability-central/README.md` — chart-specific knobs
- `docs/operations/deployment/deploy-observability-master.md` — install sequence
- `docs/operations/logs/victoria-logs-alerting.md` — LogsQL alerting on Victoria Logs
