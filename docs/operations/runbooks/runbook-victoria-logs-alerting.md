# Runbook: Victoria Logs content alerts

Operational guide for Grafana log-content alerts provisioned from **`victoria-logs-alerts.yml`** (Grafana org **YOUR_ORG**, org id **1**).

Repository: `YOUR_ORG/assembly/observability` (`charts/observability-central/config/grafana/provisioning/alerting/victoria-logs-alerts.yml`)

Implementation overview: **`docs/operations/logs/victoria-logs-alerting.md`**.

---

## Alert summary

| UID | Title | Severity | Window | `for` | Receiver |
|-----|-------|----------|--------|-------|----------|
| `obs-logs-oom-panic` | Container logs: OOMKilled / panic detected | critical | 5m | 2m | `assembly-teams-example` |
| `obs-logs-volume-canary` | Container log volume dropped to zero (observability namespace) | warning | 15m | 15m | `assembly-teams-example` |
| `obs-logs-hda-5xx` | HDA access logs: HTTP 5xx detected | warning | 15m | 5m | `assembly-teams-example` |

**Datasource:** Victoria Logs (`victoriametrics-logs-datasource`, uid **`victoria-logs`**). In production the URL points at **`vl-select`** (`http://vl-select.observability.svc.cluster.local:9471`).

**Org gotcha:** These rules run in **org 1 (YOUR_ORG)**. HDA access logs are often inspected in **org 3 (Access)** with the same datasource uid but different folder/dashboard context. Switch org in Grafana when validating HDA lines: `https://grafana.yourdomain.tld/?orgId=3`.

---

## Critical: `queryType: stats` for alerting

The Victoria Logs Grafana plugin (**pinned 0.32.0** in chart values) supports several query modes. For **unified alerting**, rules must use:

```yaml
queryType: stats
expr: '<LogsQL filter> | stats count() as cnt'
```

plus a **classic_conditions** expression step (refId `B`) on the numeric result.

| queryType | Alerting |
|-----------|----------|
| **stats** | Works — returns Time/Value series |
| instant / range | **Broken** — logs-shaped frame; Grafana error: `input data must be a wide series but got type long` |

Do not “fix” firing issues by switching to instant/range without a plugin/chart change that proves wide-series support.

---

## Critical: ConfigMap provisioning (no glob)

Alert YAML is mounted via ConfigMap **`grafana-alerting`**. Only files listed in **`templates/configmaps/configmap-grafana-alerting.yaml`** are loaded.

Adding a new `*.yml` under `config/grafana/provisioning/alerting/` **without** updating that template means Grafana never sees the rules.

**Provenance:** Do not recreate the same rule UIDs in the UI (api provenance → file conflict, Grafana CrashLoop on upgrade).

---

## Diagnosis by alert

### `obs-logs-oom-panic`

**Meaning:** At least one container log line in the last 5 minutes matched `OOMKilled` or `panic:` in `_msg`.

**Explore (org 1, Victoria Logs, stats or log query):**

```logsql
{k8s.container.name!=""} AND (_msg:"OOMKilled" OR _msg:"panic:")
```

Narrow by Kubernetes labels when present: `k8s.namespace.name`, `k8s.pod.name`, `k8s.container.name`.

**Common causes:**

1. Real OOMKill (check pod status / limits / node pressure).
2. Application panic stack trace in logs.
3. False positive from unrelated text containing `panic:` — rare; confirm line content in Explore.

**From cluster (optional):**

```bash
# On observability node (microk8s)
microk8s kubectl get pods -A | grep -i oom
microk8s kubectl describe pod <pod> -n <ns>
```

---

### `obs-logs-volume-canary`

**Meaning:** Zero log lines with `k8s.namespace.name="observability"` in the last 15 minutes for 15m (`cnt < 1`).

**Explore:**

```logsql
{k8s.namespace.name="observability"} | stats count() as cnt
```

**Common causes:**

1. **OTel logs pipeline stopped** — central Deployment or daemonset not exporting to `vl-insert`.
2. **Victoria Logs ingest/select unhealthy** — `vl-insert` / `vl-storage` pods not Ready.
3. **Mis-labeling** — logs still ingested but without `k8s.namespace.name=observability` (less common for in-cluster filelog).

**Checks:**

```bash
microk8s kubectl get pods -n observability -l app.kubernetes.io/name=vlinsert
microk8s kubectl get pods -n observability -l app.kubernetes.io/name=vlselect
microk8s kubectl logs -n observability deploy/otel-collector-central --tail=80 | grep -i error
microk8s kubectl get pods -n observability -l app.kubernetes.io/name=opentelemetry-collector
```

**Stats query from inside cluster (same as alerting engine path):**

```bash
microk8s kubectl exec -n observability deploy/vl-select -- \
  wget -qO- 'http://127.0.0.1:9471/select/logsql/stats_query?query=%7Bk8s.namespace.name%3D%22observability%22%7D%20%7C%20stats%20count%28%29'
```

---

### `obs-logs-hda-5xx`

**Meaning:** At least one HDA access log with HTTP status ≥ 500 in the last 15 minutes (`for` 5m).

**Explore (org 1 or 3):**

```logsql
job:="nginx_hda" status:>=500
```

Broader context:

```logsql
team:="access" "service.name":="hda" job:="nginx_hda"
```

**Stats (matches alert):**

```logsql
job:="nginx_hda" status:>=500 | stats count() as cnt
```

**Common causes:**

1. Real APISIX/upstream/backend 5xx.
2. **Stale or missing ingestion** — no recent lines (alert stays OK due to `noDataState: OK`; verify volume separately):

   ```logsql
   job:="nginx_hda" | stats count() as cnt
   ```

3. **Empty log body / missing `_msg`** on access logs — OTel **`transform/ensure-log-body`** on central collector; see implementation doc.

**Host / shipper notes:** `.local/access-notes-hda.md` (interim fluent-bit user service, APISIX log path). Do not change host config via this runbook without Access team coordination.

---

## Resolution (GitOps)

| Change | Where |
|--------|--------|
| Threshold, window, new LogsQL rule | `config/grafana/provisioning/alerting/victoria-logs-alerts.yml` |
| Mount new alerting file | `templates/configmaps/configmap-grafana-alerting.yaml` |
| OTel body backfill / ingest URL | `values.yaml` / `values-production.yaml` / `k8s-observability` Argo overlay |
| Plugin version | `kube-prometheus-stack.grafana.plugins` in `values.yaml` |

After merge: Argo CD sync **`observability-central`** → Grafana pod reloads provisioning → confirm rule state in **Alerting** UI (org 1).

---

## Post-fix verification

1. **Explore:** stats or log query returns expected counts/lines for the scenario you fixed.
2. **Grafana → Alerting:** rule **Normal** (or test notification if you deliberately triggered a canary).
3. **Teams:** for production validation, prefer a controlled test (as with `obs-logs-oom-panic` E2E on 2026-09-23) rather than leaving critical rules in FIRING.

---

## Incident history

| Date | Alert | Notes |
|------|-------|-------|
| 2026-09-23 | `obs-logs-oom-panic` | E2E Teams delivery verified (FIRING → RESOLVED). |
| 2026-09-17 – 2026-09-23 | (no alert; data gap) | HDA nginx log tail frozen; APISIX logs not shipped until interim fluent-bit user service (2026-09-23). Tune `obs-logs-hda-5xx` after ~1 week stable ingest. |

---

## Related documents

- `docs/operations/logs/victoria-logs-alerting.md` — pipeline and rule definitions
- `runbook-observability.md` — cluster access, Grafana admin secret
- `runbook-post-deploy-checks.md` — post-deploy checks
