# Victoria Logs alerting and log pipeline (Assembly)

Implementation notes for **ASM26** log-content alerting on the central observability stack (`k8s-observability` / `grafana.yourdomain.tld`).

Repository: `YOUR_ORG/assembly/observability` — chart `charts/observability-central`.

---

## Architecture

```text
Edge / external hosts          Central cluster (observability)
─────────────────────          ───────────────────────────────
OTLP HTTP ──────────────────► otel-collector-central (Deployment)
  otel.yourdomain.tld      processors: transform/ensure-log-body, …
  /v1/logs                        exporters: otlphttp/victorialogs
                                       │
K8s nodes ──► otel-daemonset ──────────┘
  filelog (container logs)              ▼
                                 vl-insert (Victoria Logs Cluster)
                                       │
                                       ▼
                                 vl-storage (retention 7d in production)
                                       │
                                       ▼
                                 vl-select ◄── Grafana datasource uid=victoria-logs
                                       │
                                       ▼
                                 Grafana unified alerting (org 1, file-provisioned rules)
                                       │
                                       ▼
                                 Teams (receiver assembly-teams-example)
```

**Production backend:** Victoria Logs **Cluster** (`vl-insert` / `vl-select` / `vl-storage`), not `victoria-logs-single`. Ingest and query URLs are overridden in the assembly Argo CD Application (`k8s-observability` → `observability-central.yaml`) and mirrored in `values-production.yaml` in this repo.

**Grafana organisations (logs):**

| Org ID | Name | Typical log queries |
|--------|------|---------------------|
| 1 | YOUR_ORG | Platform-wide; **Victoria Logs content alerts** (`victoria-logs-alerts.yml`) |
| 3 | Access | HDA / APISIX access logs (`team="access"`, `job="nginx_hda"`) — see Access dashboards |

---

## OTel processor: `transform/ensure-log-body`

**Location:** `charts/observability-central/values.yaml` → `otel-deploy.config.processors.transform/ensure-log-body` (same pattern on `otel-daemonset` where applicable).

**Problem:** Some OTLP log records arrive with rich attributes (e.g. nginx/APISIX access: `request`, `status`, `method`) but an **empty `LogRecord.Body`**. VictoriaLogs derives the searchable `_msg` field from the body; empty body → `"missing _msg field"` in Explore and breaks LogsQL that searches `_msg`.

**Behaviour:** If `body` is nil and attribute `request` is set, copy `request` into `body`. Well-formed container logs (filelog with raw line in body) and OTLP logs that already have a body are unchanged.

**Commit:** `48a0bd3` — `fix(otel): ensure log body is populated and document filelog parity`.

---

## Grafana plugin pin

**Location:** `kube-prometheus-stack.grafana.plugins` in `values.yaml`.

```yaml
plugins:
  - victoriametrics-logs-datasource 0.32.0
```

Log alerting rules require **`queryType: stats`** on the Victoria Logs datasource. With `instant` / `range`, the plugin returns a logs-shaped frame and Grafana alerting fails with `input data must be a wide series but got type long`. Pinning **0.32.0** avoids silent breakage on Grafana pod rollout when the plugin resolves to a newer version.

**Commit:** `36f3f07` — `fix(grafana): pin victoriametrics-logs-datasource plugin version`.

---

## Alert rules (org 1)

**Source file:** `charts/observability-central/config/grafana/provisioning/alerting/victoria-logs-alerts.yml`

**Provisioning:** Embedded explicitly in ConfigMap `grafana-alerting` (`templates/configmaps/configmap-grafana-alerting.yaml`). This file is **not** picked up by a glob; any new alerting YAML must be listed there.

**Do not** recreate these rule UIDs via Grafana UI/API — provenance must stay `file` or Grafana 12 can fail startup.

| UID | Purpose | LogsQL (stats) | Threshold | `for` |
|-----|---------|----------------|-----------|-------|
| `obs-logs-oom-panic` | OOMKilled / panic in container logs | `{k8s.container.name!=""} AND (_msg:"OOMKilled" OR _msg:"panic:") \| stats count() as cnt` | cnt > 0 | 2m |
| `obs-logs-volume-canary` | Log pipeline canary (observability namespace) | `{k8s.namespace.name="observability"} \| stats count() as cnt` | cnt < 1 | 15m |
| `obs-logs-hda-5xx` | HDA access 5xx | `job:="nginx_hda" status:>=500 \| stats count() as cnt` | cnt > 0 | 5m |

All three use **`noDataState: OK`** and **`execErrState: OK`** while the pipeline and HDA ingestion stabilise (see runbook for when to revisit).

**Commit:** `cd63a61` — `feat(alerting): add victoria-logs content alerts (3 rules)`.

**E2E validation:** `obs-logs-oom-panic` verified in Teams **2026-09-23** (FIRING → RESOLVED).

Operational diagnosis: **`docs/operations/runbooks/runbook-victoria-logs-alerting.md`**.

---

## HDA access log ingestion (definitive fix, 2026-09-23)

**Symptom (2026-09-17 – 2026-09-23):** HDA APISIX access logs stopped updating in Victoria Logs when nginx was replaced by APISIX; system **fluent-bit** still tailed frozen nginx JSON under `/var/log/nginx/`.

**Interim shipper (2026-09-23 morning, retired same day):** user-level `fluent-bit-hda-logs.service` on the HDA VM restored ingest until root SSH was available. It was **stopped and disabled** after the system shipper was fixed.

**Current state (host, not in this repo):** **`fluent-bit.service`** (root/systemd) tails APISIX combined access log at `/home/YOUR_ORG/apisix-stack/apache-apisix-3.18.0/logs/access.log` with parser **`apisix_hda`**, same FILTER/OUTPUT as before (OTLP to `otel.yourdomain.tld/v1/logs`, labels `team=access`, `service.name=hda`, `job=nginx_hda`). Config backup on host: `/etc/fluent-bit/fluent-bit.conf.bak.20260923124257`.

**Operational detail (SSH root vs `eodc`, Grafana org 3 queries):** `.local/access-notes-hda.md` (not committed).

**Alerting note (ASM26-433 / `obs-logs-hda-5xx`):** Ingestion path is no longer interim; revisit `noDataState: OK` / thresholds after ~1 week of stable volume if desired.

---

## Related GitOps repos

| Repo | Role |
|------|------|
| `assembly/observability` (this repo) | Helm chart, alert YAML, OTel processors, `values-production.yaml` |
| `k8s-observability` | Argo CD Application `observability-central.yaml` — live production overrides (Gateway, VL cluster, OTel endpoints, storage class) |

---

## Related documents

- `docs/operations/runbooks/runbook-victoria-logs-alerting.md` — alert response
- `docs/access/grafana-mission-isolation.md` — org IDs and teams
- `docs/architecture/production-scalability.md` — `values-production.yaml` usage
- `charts/observability-central/README.md` — Explore / Drilldown entry points
