# Victoria Logs alerting and log pipeline

Implementation notes for **log-content alerting** on the central observability stack (`charts/observability-central`).

Repository: this public clone — chart path `charts/observability-central`.

---

## Architecture

```text
Edge / external hosts          Central cluster (observability)
─────────────────────          ───────────────────────────────
OTLP HTTP ──────────────────► otel-collector (Deployment / gateway)
  otel.yourdomain.tld           processors: transform/ensure-log-body, …
  /v1/logs                      exporters: otlphttp/victorialogs
                                       │
K8s nodes ──► otel-daemonset ──────────┘
  filelog (container logs)              ▼
                                 vl-insert (Victoria Logs Cluster in production)
                                       │
                                       ▼
                                 vl-storage (retention per values)
                                       │
                                       ▼
                                 vl-select ◄── Grafana datasource uid=victoria-logs
                                       │
                                       ▼
                                 Grafana unified alerting (file-provisioned rules)
```

**Lab:** Victoria Logs **Single** (`victoria-logs-single`). **Production overlay** (`values-production.yaml`): Victoria Logs **Cluster** (`vl-insert` / `vl-select` / `vl-storage`) with OTel insert URL and Grafana query URL updated to match.

**Grafana organisations:** Mission-specific orgs (see `docs/access/grafana-mission-isolation.md`) can share the same Victoria Logs datasource UID while using different folders and dashboards. Platform-wide log alerts typically live in the default org.

---

## OTel processor: `transform/ensure-log-body`

**Location:** `charts/observability-central/values.yaml` → `otel-deploy.config.processors.transform/ensure-log-body` (same pattern on `otel-daemonset` where applicable).

**Problem:** Some OTLP log records arrive with rich attributes (for example access logs: `request`, `status`, `method`) but an **empty `LogRecord.Body`**. Victoria Logs derives searchable `_msg` from the body; an empty body breaks LogsQL that expects line text.

**Behaviour:** If `body` is nil and attribute `request` is set, copy `request` into `body`. Container logs that already populate the body are unchanged.

---

## Grafana plugin pin

**Location:** `kube-prometheus-stack.grafana.plugins` in `values.yaml`.

```yaml
plugins:
  - victoriametrics-logs-datasource 0.32.0
```

Log alerting rules require **`queryType: stats`** on the Victoria Logs datasource. With `instant` / `range`, the plugin returns a logs-shaped frame and Grafana alerting fails with `input data must be a wide series but got type long`. Pinning **0.32.0** avoids silent breakage on Grafana pod rollout.

---

## Alert rules (file-provisioned)

**Source file:** `charts/observability-central/config/grafana/provisioning/alerting/victoria-logs-alerts.yml`

**Provisioning:** Embedded in ConfigMap `grafana-alerting` (`templates/configmaps/configmap-grafana-alerting.yaml`). New alerting YAML must be listed there explicitly (no glob).

**Do not** recreate these rule UIDs via the Grafana UI/API — provenance must stay `file` on Grafana 12.

| UID | Purpose | LogsQL (stats) | Threshold | `for` |
|-----|---------|----------------|-----------|-------|
| `obs-logs-oom-panic` | OOMKilled / panic in container logs | `{k8s.container.name!=""} AND (_msg:"OOMKilled" OR _msg:"panic:") \| stats count() as cnt` | cnt > 0 | 2m |
| `obs-logs-volume-canary` | Log pipeline canary (observability namespace) | `{k8s.namespace.name="observability"} \| stats count() as cnt` | cnt < 1 | 15m |
| `obs-logs-hda-5xx` | Example access-log 5xx rule | `job:="nginx_hda" status:>=500 \| stats count() as cnt` | cnt > 0 | 5m |

Adjust or remove example rules (such as access-log 5xx) to match your ingest labels. **`noDataState`** / **`execErrState`** are often set to `OK` while pipelines stabilize.

Operational diagnosis: **`docs/operations/runbooks/runbook-victoria-logs-alerting.md`**.

---

## External log shippers (optional)

Hosts outside the cluster can ship logs with **Fluent Bit**, **Filebeat**, or any OTLP HTTP client to `https://otel.yourdomain.tld/v1/logs`. Use stable resource attributes (`service.name`, `job`, `team`) so LogsQL alerts and dashboards stay predictable.

---

## Related documents

- `docs/operations/runbooks/runbook-victoria-logs-alerting.md` — alert response
- `docs/access/grafana-mission-isolation.md` — org IDs and teams
- `docs/architecture/production-scalability.md` — `values-production.yaml` usage
- `charts/observability-central/README.md` — Explore / Drilldown entry points
