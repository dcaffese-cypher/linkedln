# Documentation

Index for the public **observability-security-stack** repository. Stack summary: **OTLP → OpenTelemetry gateway → Victoria Metrics (metrics) and Victoria Logs (logs)**; **Prometheus** for scrapes; **Grafana** for visualization and alerting.

Root overview: [../README.md](../README.md) · [../ARCHITECTURE.md](../ARCHITECTURE.md)

---

## Access

| Document | Purpose |
|----------|---------|
| [access/grafana-mission-isolation.md](access/grafana-mission-isolation.md) | Grafana organisations per mission and GitHub team mapping. |

---

## Operations

| Document | Purpose |
|----------|---------|
| [operations/runbooks/runbook-observability.md](operations/runbooks/runbook-observability.md) | Cluster access, Grafana, routing/TLS, common issues, restarts. |
| [operations/runbooks/runbook-post-deploy-checks.md](operations/runbooks/runbook-post-deploy-checks.md) | Post-deploy validation: routes, certs, endpoints, datasources. |
| [operations/runbooks/runbook-vm-restore.md](operations/runbooks/runbook-vm-restore.md) | Victoria Metrics restore from S3 backups. |
| [operations/runbooks/runbook-httproute-probe-failed.md](operations/runbooks/runbook-httproute-probe-failed.md) | HTTPRoute blackbox alert: diagnosis and GitOps fix. |
| [operations/runbooks/runbook-victoria-logs-alerting.md](operations/runbooks/runbook-victoria-logs-alerting.md) | Victoria Logs content alerts: LogsQL, `queryType: stats`, org context. |
| [operations/logs/victoria-logs-alerting.md](operations/logs/victoria-logs-alerting.md) | Log pipeline, OTel `ensure-log-body`, provisioned alert rules. |

---

## Deployment

| Document | Purpose |
|----------|---------|
| [operations/deployment/deploy-observability-master.md](operations/deployment/deploy-observability-master.md) | Deploy from repo: Helm, values, verification. |
| [operations/deployment/argocd-phase3-phase4-plan.md](operations/deployment/argocd-phase3-phase4-plan.md) | Argo CD: repo registration and single-application strategy. |

---

## Architecture

| Document | Purpose |
|----------|---------|
| [architecture/architecture-and-status-observability.md](architecture/architecture-and-status-observability.md) | Central stack layout, risks, and reference checklist. |
| [architecture/production-scalability.md](architecture/production-scalability.md) | Production scaling: Victoria Metrics/Logs, Prometheus HA scrapes, OTel. |
| [architecture/security-observability-blueprint.md](architecture/security-observability-blueprint.md) | Security architecture (Falco, Trivy, Kyverno) integrated with Victoria Logs. |

---

## Multi-cluster

| Document | Purpose |
|----------|---------|
| [multi-cluster/multi-cluster-observability-status.md](multi-cluster/multi-cluster-observability-status.md) | Edge → central OTLP pattern and rollout notes. |
| [multi-cluster/multi-cluster-labels-schema.md](multi-cluster/multi-cluster-labels-schema.md) | Label schema for metrics and logs across clusters. |
| [multi-cluster/otel-endpoint-cloud-team.md](multi-cluster/otel-endpoint-cloud-team.md) | OTel endpoint and attributes for external OTLP clients. |

---

## Cloud mission (Grafana API-owned alerting)

| Document | Purpose |
|----------|---------|
| [cloud-mission/cloud-mission-alerting-recreate.md](cloud-mission/cloud-mission-alerting-recreate.md) | Recreate org-scoped alerting if `grafana.db` is lost. |
| [cloud-mission/cloud-mission-alerting-rules.yaml](cloud-mission/cloud-mission-alerting-rules.yaml) | Rule definitions (no secrets). |
| [cloud-mission/cloud-mission-teams-template.tmpl](cloud-mission/cloud-mission-teams-template.tmpl) | Teams notification template. |
