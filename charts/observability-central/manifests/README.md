# manifests/

Resources that live **outside** the Helm release.

## SNMP Exporter auth (Cumulus)

Create before enabling `snmpExporter` (or before the first sync if it is already enabled). Prefer the gitignored apply-ready Secret:

```bash
# From repo root (file is under .local/ — never commit):
kubectl apply -f .local/cumulus-snmp-exporter-auth.yaml -n observability
kubectl rollout restart deploy/snmp-exporter -n observability
```

Or fill the tracked example (placeholders only):

```bash
cp manifests/snmp-exporter-auth.example.yaml /tmp/snmp-exporter-auth.yaml
# Edit SNMPv3 fields — do not commit the filled file.
kubectl apply -f /tmp/snmp-exporter-auth.yaml -n observability
```

Secret name: `snmp-exporter-auth`. Key: `auth.yaml`. Auth profile name must be `cumulus_v3` (scrape params in `values.yaml`). Ops notes: `.local/cumulus-snmp-secrets.md`. LLDP stays empty until LLDP-MIB is enabled on the switches.
## Grafana dashboards

Dashboard JSON files are managed in **k8s-infra** and applied by the GitLab CI pipeline:

```
k8s-infra/cluster/templates/observability-dashboards-configmap.yaml
```

To update dashboards: regenerate the ConfigMap and open an MR in `k8s-infra`:

```bash
kubectl create configmap grafana-dashboards-json \
  -n observability \
  --from-file=charts/observability-central/config/grafana/provisioning/dashboards/json/ \
  --dry-run=client -o yaml > /path/to/k8s-infra/cluster/templates/observability-dashboards-configmap.yaml
```

Grafana picks up changes automatically via the provisioning sidecar.

## OTel RBAC

ServiceAccount, ClusterRole, and ClusterRoleBinding for the OTel Collector
(`k8s_cluster` receiver) are managed in **k8s-infra** and applied by the GitLab CI pipeline:

```
k8s-infra/cluster/templates/observability-rbac.yaml
```

## OTel Logs DaemonSet

Collects container logs from `/var/log/pods/` on each node and ships them to VictoriaLogs.
Deployed as a separate Helm release to keep it decoupled from the main chart.

```bash
helm install otel-logs-collector open-telemetry/opentelemetry-collector \
  -n observability \
  -f charts/observability-central/manifests/otel-logs-daemonset-values.yaml
```

To upgrade:

```bash
helm upgrade otel-logs-collector open-telemetry/opentelemetry-collector \
  -n observability \
  -f charts/observability-central/manifests/otel-logs-daemonset-values.yaml
```
