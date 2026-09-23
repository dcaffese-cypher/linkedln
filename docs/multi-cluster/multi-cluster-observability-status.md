# Multi-cluster observability: status and next steps

**Short answer:** Edge clusters run **observability-edge** (OTel DaemonSet, optional local Prometheus for blackbox federation). Telemetry reaches the **central** cluster via OTLP; the gateway stores **metrics in Victoria Metrics** and **logs in Victoria Logs**.

---

## 1. Pattern

| Location | What runs | Where telemetry goes |
|----------|-----------|----------------------|
| **Central cluster** | `observability-central` (Prometheus scrapes, Victoria Metrics, Victoria Logs, OTel gateway + DaemonSet, Grafana) | Metrics and logs stay on the central plane; Grafana queries all datasources. |
| **Remote / edge clusters** | `observability-edge` OTel DaemonSet; optional kube-prometheus-stack for blackbox scrape + federate | **OTLP** → `https://otel.yourdomain.tld` → central Victoria Metrics + Victoria Logs. |

Multi-cluster **log and metric forwarding via OTLP** is the supported contract. Prometheus on edge clusters is primarily for **local blackbox probes** federated into central Victoria Metrics/Prometheus, not as a second long-term metrics store.

---

## 2. Central endpoint

The OTel Collector gateway (`otel-deploy`) on the central cluster is exposed at:

- **URL:** `https://otel.yourdomain.tld`
- **Metrics (OTLP HTTP):** `https://otel.yourdomain.tld/v1/metrics`
- **Logs (OTLP HTTP):** `https://otel.yourdomain.tld/v1/logs`

The gateway forwards metrics to Victoria Metrics and logs to Victoria Logs in the `observability` namespace.

Details for external teams (labels, attributes, cutover): [otel-endpoint-cloud-team.md](./otel-endpoint-cloud-team.md).

---

## 3. Rollout notes

### Victoria Logs cluster (production)

Lab uses **Victoria Logs Single**. Production merges **`values-production.yaml`**: enable **Victoria Logs cluster**, point OTel insert URLs at `vl-insert`, and point Grafana at `vl-select`.

### De-duplicate kubelet / node collectors

`kube-prometheus-stack` and `otel-daemonset` can both collect node/kubelet metrics on the same cluster. After OTel DaemonSet coverage is confirmed on edge clusters, disable redundant scrapers in edge kube-prometheus values to avoid duplicate series.

### Alerts and dashboards

- Central alert rules: `charts/observability-central/config/grafana/provisioning/alerting/`
- HTTPRoute availability: blackbox federate from edge → central; see `runbook-httproute-probe-failed.md`
- Label conventions: [multi-cluster-labels-schema.md](./multi-cluster-labels-schema.md)

---

## 4. Related documents

- [multi-cluster-labels-schema.md](./multi-cluster-labels-schema.md)
- [otel-endpoint-cloud-team.md](./otel-endpoint-cloud-team.md)
- [../architecture/architecture-and-status-observability.md](../architecture/architecture-and-status-observability.md)
