#!/usr/bin/env python3
"""
generate-blackbox-targets.py — ASM26-351

Reads HTTPRoute YAML files from a cluster's crds/routes/ directory and emits a
Helm values file for charts/observability-edge that:
  1. Enables the prometheus-blackbox-exporter subchart.
  2. Replaces otel-deploy.config.receivers.prometheus.config.scrape_configs
     with a complete list: federate + blackbox jobs (SSO, public, MCP).

WHY the file must be self-contained
-------------------------------------
Helm merges dicts deeply but REPLACES lists entirely when a later values file
sets the same key.  If we only emitted the blackbox job, the 'federate' job in
values.yaml would be silently dropped at helm upgrade time.  So this script
always emits both jobs together.

Usage
-----
  python3 scripts/generate-blackbox-targets.py \\
      --routes-dir .local/repos/k8s-development/resources/crds/routes \\
      --cluster-name development \\
      --output charts/observability-edge/values-blackbox-targets-development.yaml

When routes change in k8s-<cluster>:
  1. Re-run this script with the updated routes directory.
  2. Commit the refreshed values-blackbox-targets-<cluster>.yaml.
  3. Argo syncs the observability-edge release; blackbox reschedules probes.

Probe strategy
--------------
  - One probe URL per HTTPRoute: https://<first-hostname><path>
  - Path: PROBE_PATH_OVERRIDES, else first HTTPRoute path with a health keyword,
    else /
  - Module: https_sso (SSO routes), https_mcp (MCP APIs), https_2xx (public)
"""

import argparse
import glob
import os
import sys
from collections import defaultdict

import yaml

HEALTH_PATH_KEYWORDS = ("health", "ready", "alive", "ping", "status")

DEFAULT_PROMETHEUS_ENDPOINT = (
    "observability-edge-kube-pr-prometheus.observability.svc.cluster.local:9090"
)

# HTTPRoute metadata.name values that sit behind Assembly SSO (IdP redirect / 401).
SSO_ROUTE_NAMES = frozenset(
    {
        "airflow-route",
        "argo-workflows-route",
        "chatbot-route",
        "dask-gateway-route",
        "data-access-route",
        "greenforce-route",
        "harbor-route",
        "jupyterhub-route",
        "portal-route",
        "rossihni-route",
    }
)

# Routes that need a non-root path or non-2xx success semantics for blackbox.
PROBE_PATH_OVERRIDES: dict[str, str] = {
    "dask-gateway-route": "/api/health",
    "stac-mcp-route": "/mcp",
}

MCP_ROUTE_NAMES = frozenset({"stac-mcp-route"})

BLACKBOX_JOB_BY_MODULE = {
    "https_sso": "blackbox-httproutes",
    "https_2xx": "blackbox-httproutes-public",
    "https_mcp": "blackbox-httproutes-mcp",
}

MODULE_DOC = {
    "https_sso": "SSO-protected; accepts 200/301/302/401/403, follow_redirects: false",
    "https_2xx": "Public API endpoint; expects 200/302/401",
    "https_mcp": "MCP HTTP API; accepts 200/302/401/405/406 on configured path",
}


def _probe_module(route_name: str) -> str:
    if route_name in MCP_ROUTE_NAMES:
        return "https_mcp"
    if route_name in SSO_ROUTE_NAMES:
        return "https_sso"
    return "https_2xx"


def _best_probe_path(route_name: str, rules: list) -> str:
    if route_name in PROBE_PATH_OVERRIDES:
        return PROBE_PATH_OVERRIDES[route_name]
    for rule in rules:
        for match in rule.get("matches", []):
            path_spec = match.get("path", {})
            pval = path_spec.get("value", "/")
            if not pval or pval == "/":
                continue
            lower = pval.lower()
            if any(k in lower for k in HEALTH_PATH_KEYWORDS):
                return pval
    return "/"


def collect_targets(routes_dir: str) -> list[dict]:
    """Parse all HTTPRoute YAMLs and return probe URL records."""
    targets = []
    pattern = os.path.join(routes_dir, "*.yaml")
    for path in sorted(glob.glob(pattern)):
        fname = os.path.basename(path)
        with open(path) as fh:
            for doc in yaml.safe_load_all(fh):
                if not doc or doc.get("kind") != "HTTPRoute":
                    continue
                route_name = doc["metadata"]["name"]
                spec = doc.get("spec", {})
                hostnames = spec.get("hostnames", [])
                if not hostnames:
                    continue
                hostname = hostnames[0]
                probe_path = _best_probe_path(route_name, spec.get("rules", []))
                url = f"https://{hostname}{probe_path}"
                module = _probe_module(route_name)
                targets.append(
                    {
                        "name": route_name,
                        "source_file": fname,
                        "url": url,
                        "hostname": hostname,
                        "module": module,
                    }
                )
    return targets


def _blackbox_relabel_configs(cluster_name: str) -> list[dict]:
    return [
        {
            "source_labels": ["__address__"],
            "target_label": "__param_target",
        },
        {
            "source_labels": ["__param_target"],
            "target_label": "instance",
        },
        {
            "target_label": "__address__",
            "replacement": "blackbox-exporter:9115",
        },
        {
            "target_label": "cluster",
            "replacement": cluster_name,
        },
    ]


def build_scrape_configs(
    targets: list[dict],
    cluster_name: str,
    prometheus_endpoint: str,
) -> list[dict]:
    """Build federate + one blackbox scrape job per probe module."""
    federate_selectors = [
        '{job="node-exporter"}',
    ]
    for module in ("https_sso", "https_2xx", "https_mcp"):
        job = BLACKBOX_JOB_BY_MODULE[module]
        if any(t["module"] == module for t in targets):
            federate_selectors.append(f'{{job="{job}"}}')

    federate_job = {
        "job_name": "federate",
        "honor_labels": True,
        "metrics_path": "/federate",
        "params": {"match[]": federate_selectors},
        "static_configs": [{"targets": [prometheus_endpoint]}],
    }

    by_module: dict[str, list[str]] = defaultdict(list)
    for t in targets:
        by_module[t["module"]].append(t["url"])

    scrape_configs = [federate_job]
    for module in ("https_sso", "https_2xx", "https_mcp"):
        urls = by_module.get(module)
        if not urls:
            continue
        scrape_configs.append(
            {
                "job_name": BLACKBOX_JOB_BY_MODULE[module],
                "metrics_path": "/probe",
                "params": {"module": [module]},
                "static_configs": [{"targets": urls}],
                "relabel_configs": _blackbox_relabel_configs(cluster_name),
            }
        )

    return scrape_configs


def _classification_header(targets: list[dict]) -> list[str]:
    lines = [
        "# Route classification (ASM26-351):",
    ]
    for module in ("https_sso", "https_2xx", "https_mcp"):
        lines.append(f"#   {module}  — {MODULE_DOC[module]}")
        lines.append("#")
        group = [t for t in targets if t["module"] == module]
        if not group:
            lines.append(f"# ({module}: none)")
            lines.append("#")
            continue
        label = {
            "https_sso": "SSO-protected routes",
            "https_2xx": "Public routes",
            "https_mcp": "MCP routes",
        }[module]
        lines.append(f"# {label} ({module}):")
        for t in group:
            lines.append(f"#   {t['url']}  ({t['source_file']})")
        lines.append("")
    return lines


def render_values(
    targets: list[dict],
    cluster_name: str,
    prometheus_endpoint: str,
) -> str:
    """Render the Helm values YAML string."""
    scrape_configs = build_scrape_configs(targets, cluster_name, prometheus_endpoint)

    values = {
        "prometheus-blackbox-exporter": {
            "enabled": True,
        },
        "otel-deploy": {
            "config": {
                "receivers": {
                    "prometheus": {
                        "config": {
                            "scrape_configs": scrape_configs,
                        }
                    }
                }
            }
        },
    }

    header_lines = [
        "# AUTO-GENERATED by scripts/generate-blackbox-targets.py — do not edit by hand.",
        f"# Source: {cluster_name} HTTPRoutes ({len(targets)} routes)",
        "# Regenerate:",
        "#   python3 scripts/generate-blackbox-targets.py \\",
        f"#     --routes-dir .local/repos/k8s-{cluster_name}/resources/crds/routes \\",
        f"#     --cluster-name {cluster_name} \\",
        f"#     --output charts/observability-edge/values-blackbox-targets-{cluster_name}.yaml",
        "#",
        "# Apply as an additional Helm values override in the Argo Application for",
        "# charts/observability-edge in the corresponding cluster.",
        "# No changes to the cluster's own CI/CD YAML are required.",
        "#",
        "# NOTE: This file carries a complete otel-deploy scrape_configs list",
        "# (federate + blackbox-httproutes*) because Helm replaces lists rather",
        "# than appending to them.  Always regenerate instead of editing manually.",
        "#",
    ]
    header_lines.extend(_classification_header(targets))

    return "\n".join(header_lines) + "\n" + yaml.dump(
        values, default_flow_style=False, sort_keys=False
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--routes-dir",
        required=True,
        help="Path to a cluster's crds/routes/ directory containing HTTPRoute YAMLs.",
    )
    parser.add_argument(
        "--cluster-name",
        required=True,
        help="Short cluster identifier used in labels and the output filename.",
    )
    parser.add_argument(
        "--output",
        default="-",
        help="Output file path.  Use '-' (default) to print to stdout.",
    )
    parser.add_argument(
        "--prometheus-endpoint",
        default=DEFAULT_PROMETHEUS_ENDPOINT,
        help="Prometheus federation endpoint (host:port) for the federate scrape job.",
    )
    args = parser.parse_args()

    if not os.path.isdir(args.routes_dir):
        print(
            f"ERROR: --routes-dir '{args.routes_dir}' does not exist.",
            file=sys.stderr,
        )
        sys.exit(1)

    targets = collect_targets(args.routes_dir)
    if not targets:
        print(
            f"WARNING: No HTTPRoute resources found in '{args.routes_dir}'.",
            file=sys.stderr,
        )

    rendered = render_values(targets, args.cluster_name, args.prometheus_endpoint)

    if args.output == "-":
        print(rendered)
    else:
        out_dir = os.path.dirname(args.output)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output, "w") as fh:
            fh.write(rendered)
        print(f"Written {len(targets)} targets → {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
