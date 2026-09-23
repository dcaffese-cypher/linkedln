# Runbook: HTTPRoute Probe Failed

Operational guide for Grafana alert **HTTPRoute Probe Failed** (`blackbox-probe-success`, team **assembly**, severity **warning**).

Repository: `YOUR_ORG/assembly/observability` (`charts/observability-central` alert rules, `charts/observability-edge` blackbox targets)

---

## Alert summary

| Field | Value |
|-------|--------|
| **Title** | HTTPRoute Probe Failed |
| **UID** | `blackbox-probe-success` |
| **Condition** | `probe_success{cluster=~".+"} < 1` for **5 minutes** |
| **Receiver** | `assembly-teams-example` |
| **Datasource** | Victoria Metrics (federated blackbox metrics from edge clusters) |

**Annotations:**

- Summary: `HTTPRoute probe failing on {{ $labels.instance }} (cluster: {{ $labels.cluster }})`
- Description: Blackbox probe for the instance has been failing for more than 5 minutes.

Probe metrics originate from **observability-edge** on each assembly cluster: the OTel collector scrapes the in-cluster **prometheus-blackbox-exporter**, and the central stack federates jobs `blackbox-httproutes`, `blackbox-httproutes-public`, and `blackbox-httproutes-mcp`.

---

## Common causes

1. **Wrong probe path (most common for new HTTPRoutes)** — The generator defaults to `/` when no health-like path exists on the HTTPRoute. Many apps return **404 on `/`** while a dedicated health or API path returns success (see incident 2026-09-22 below).
2. **Wrong blackbox module** — SSO routes need `https_sso`, public APIs `https_2xx`, MCP endpoints `https_mcp` (accepts 405/406 where applicable).
3. **Real outage** — Gateway, TLS, or backend down; HTTPRoute not `Accepted` / backends unhealthy.
4. **Stale targets file** — HTTPRoutes changed in `k8s-<cluster>` but `values-blackbox-targets-<cluster>.yaml` was not regenerated and committed.
5. **Federate gap** — Edge Prometheus scrapes probes but central federate `match[]` omits the blackbox job label set.

---

## Diagnosis

### 1. Confirm failing target in Grafana / VM

```promql
probe_success{cluster="<cluster>", instance=~".+"} == 0
```

Also inspect:

```promql
probe_http_status_code{cluster="<cluster>", instance="<url>"}
probe_duration_seconds{cluster="<cluster>", instance="<url>"}
```

Dashboard (if provisioned): **Assembly HTTPRoutes Blackbox** (`assembly-httproutes-blackbox.json`).

### 2. Reproduce from outside the cluster

```bash
curl -sS -o /dev/null -w '%{http_code}\n' 'https://<host>/'
curl -sS -o /dev/null -w '%{http_code}\n' 'https://<host>/<candidate-path>'
```

Compare status codes with the blackbox module’s `valid_status_codes` in `charts/observability-edge/values.yaml`.

### 3. Reproduce via blackbox exporter (inside edge cluster)

```bash
kubectl exec -n observability deploy/observability-edge-prometheus-blackbox-exporter -- \
  wget -qO- 'http://127.0.0.1:9115/probe?target=https://<host><path>&module=https_sso' \
  | grep -E 'probe_success|probe_http_status_code'
```

Use `https_2xx` or `https_mcp` when the route is public or MCP respectively.

### 4. Check HTTPRoute status (GitOps source: `k8s-<cluster>`)

```bash
kubectl get httproute -A
kubectl describe httproute <name> -n <namespace>
```

### 5. Ignore misleading OTel labels in alert UI

An **`environment: production`** label on this alert is often **OpenTelemetry attribute noise** on the notification or related series. It does **not** mean the wrong Prometheus/Victoria Metrics datasource or cluster was queried. Trust **`cluster`** and **`instance`** on the probe metrics.

---

## Resolution (GitOps)

Do **not** patch probe URLs only on the live cluster; changes must flow through this repo and Argo CD.

### Path or module fix for a route

1. Edit **`scripts/generate-blackbox-targets.py`**:
   - Add or update **`PROBE_PATH_OVERRIDES`** keyed by HTTPRoute `metadata.name` (e.g. `dask-gateway-route` → `/api/health`).
   - For MCP APIs, add the route name to **`MCP_ROUTE_NAMES`** so it uses module **`https_mcp`** and job **`blackbox-httproutes-mcp`**.
2. If a new module or status codes are required, update **`charts/observability-edge/values.yaml`** under `prometheus-blackbox-exporter.config.modules`.
3. Regenerate targets (development example):

   ```bash
   python3 scripts/generate-blackbox-targets.py \
     --routes-dir .local/repos/k8s-development/resources/crds/routes \
     --cluster-name development \
     --output charts/observability-edge/values-blackbox-targets-development.yaml
   ```

4. Commit the script change and regenerated YAML.
5. Push to `main` (or your release branch) and sync the Argo application for **observability-edge** on the affected cluster (e.g. `development-observability-edge`).

### Real infrastructure / application failure

Fix Gateway listeners, certificates, HTTPRoute parent refs, or the backend service in the **cluster GitOps repo** (`k8s-<cluster>`). Re-run blackbox generation only if hostnames or paths on the HTTPRoute changed.

---

## Post-fix verification

1. **Argo CD:** Application **Synced** and **Healthy**.
2. **Edge Prometheus** (within ~1–2 scrape intervals):

   ```promql
   probe_success{cluster="<cluster>", instance="https://<host><path>"}
   ```

   Expect `1`.

3. **Central Victoria Metrics:** Same query after federate scrape; alert **Normal** within ~5 minutes of sustained success (alert `for: 5m`).
4. Optional: section **5. Blackbox exporter probes** in `runbook-post-deploy-checks.md`.

---

## Reference: blackbox layout (development)

| Route (HTTPRoute name) | Probe URL | Module | Job |
|------------------------|-----------|--------|-----|
| `dask-gateway-route` | `https://dask.development.yourdomain.tld/api/health` | `https_sso` | `blackbox-httproutes` |
| `stac-mcp-route` | `https://stac-mcp.development.yourdomain.tld/mcp` | `https_mcp` | `blackbox-httproutes-mcp` |

MCP module accepts HTTP **200, 302, 401, 405, 406** (406 without SSE client headers is expected for STAC MCP).

---

## Incident history: 2026-09-22 (development)

### Timeline

| When | What |
|------|------|
| From **2026-09-03** | Alert **`[FIRING:2] HTTPRoute Probe Failed`** on cluster **development**, team **assembly** (~3 weeks, severity warning). |
| **2026-09-22** ~10:50 UTC+2 | Fix deployed via GitOps (commit **`ddeb19d`** on `main`). |
| **2026-09-22** 10:59 UTC+2 | Alert **[RESOLVED]** (~9 minutes after Argo sync of `development-observability-edge`). |

### Root cause

Blackbox probed **`/`** for **dask** and **stac-mcp**. Both return **404** on the root path, so **`probe_success=0`** persisted:

| Host | `/` | Correct probe path | Expected on correct path |
|------|-----|--------------------|---------------------------|
| `dask.development.yourdomain.tld` | 404 | `/api/health` | 200 |
| `stac-mcp.development.yourdomain.tld` | 404 | `/mcp` | 406 without SSE headers (valid for `https_mcp`) |

### Fix (commit `ddeb19d`)

**Message:** `fix(blackbox): correct dask and stac-mcp HTTPRoute probes in development`

| File | Change |
|------|--------|
| `scripts/generate-blackbox-targets.py` | SSO/public/MCP classification; path overrides for dask and stac-mcp; new scrape job **`blackbox-httproutes-mcp`**. |
| `charts/observability-edge/values.yaml` | New module **`https_mcp`** with `valid_status_codes: [200, 302, 401, 405, 406]`. |
| `charts/observability-edge/values-blackbox-targets-development.yaml` | Targets: dask → `/api/health`, stac-mcp → `/mcp`; federate includes **`blackbox-httproutes-mcp`**. |

**Deploy:** push to `origin/main` → Argo CD **`development-observability-edge`** → **Synced / Healthy** → probes green → alert resolved.

### Lessons learned

- Defaulting probes to **`/`** is unsafe for HTTPRoutes that only expose APIs on subpaths.
- MCP and similar APIs need a **dedicated blackbox module** and job so success codes (e.g. 406) are not treated as failure.
- After changing routes in **`k8s-development`**, always **regenerate** blackbox values and verify **`probe_success`** before closing the alert.

---

## Related documents

- `runbook-post-deploy-checks.md` — Post-deploy blackbox checks
- `scripts/generate-blackbox-targets.py` — Source of truth for probe URL generation
- Alert definition: `charts/observability-central/config/grafana/provisioning/alerting/rules.yml` (uid `blackbox-probe-success`)
