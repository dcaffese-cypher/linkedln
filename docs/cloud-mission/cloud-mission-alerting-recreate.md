# Cloud Mission (org 5) alerting — recreate runbook

**Purpose.** org-5 "Cloud Mission" alerting is **API-owned** (`provenance: api`) and
lives **only inside `grafana.db`**. It is NOT reconstructable from the Helm chart
alone. If `grafana.db` (the `grafana` PVC) is lost, use this runbook to rebuild it.

This complements the automated backup (`grafana-db-backup` CronJob, see
`charts/observability-central/templates/grafana-backup/`), which is the primary
recovery path: **restore `grafana.db` from S3 first**; only use this runbook if no
usable DB backup exists.

> Why API-owned and not file-provisioned: file-provisioning a resource that Grafana
> already tracks as `api` CrashLoops Grafana 12 with
> `cannot change provenance from 'api' to 'file'`. Keep these resources API-owned.

## What lives only in the DB (org 5)

| Resource | Provenance | Count / detail |
|---|---|---|
| Alert rules, folder **Network Switches** (`folderUid=network-switches`) | 10 × `api`, 3 × `file` | 13 total (see below) |
| Contact point `cloud-mission-teams` (uid `ffx17m10i9wqof`) | `api` | native `teams`, webhook cu/29 |
| Contact point `Cloud` (uid `ffx17sckda41sb`) | `api` | native `teams`, webhook cu/29 (unused by policy) |
| Notification policy tree (org 5) | `api` | default + 3 routes to `cloud-mission-teams` |

The **3 file-provisioned rules** (`nw-nv-loopback`, `nw-nv-outdiscards`,
`nw-nv-stpdiscards`) come from
`charts/observability-central/config/grafana/provisioning/alerting/network-nvswitch-cloud.yml`
and are restored automatically by a chart deploy. The **other 10 rules are
API-owned** and only recoverable from `grafana.db` or via the API calls below.

The complete, current definition of all 13 rules is captured (no secrets) in:
- [`cloud-mission-alerting-rules.yaml`](./cloud-mission-alerting-rules.yaml)

The Teams notification template (native `teams`, Assembly-style) is captured in:
- [`cloud-mission-teams-template.tmpl`](./cloud-mission-teams-template.tmpl)

> **Teams format note.** Cloud uses the SAME format as the Assembly Mission channel
> for visual parity. It is the **native `teams`** integration (Grafana 12 emits a
> Power Automate-compatible Adaptive Card envelope automatically) with only
> `title`/`message` text templated — NOT a `webhook` Custom Payload Adaptive Card.
> The earlier FactSet Adaptive Card (webhook type) was replaced on 2026-09-02.

---

## 0. Prerequisites

```sh
ssh observability-1
NS=observability
POD=$(microk8s kubectl get pod -n $NS -l app.kubernetes.io/name=grafana -o jsonpath='{.items[0].metadata.name}')
U=$(microk8s kubectl get secret grafana-admin -n $NS -o jsonpath='{.data.admin-user}'|base64 -d)
P=$(microk8s kubectl get secret grafana-admin -n $NS -o jsonpath='{.data.admin-password}'|base64 -d)

# Helper: run curl inside the grafana pod against the local API.
gfa() { microk8s kubectl exec -i -n $NS $POD -c grafana -- curl -s -u "$U:$P" "$@"; }
```

All calls target **org 5** via `-H "X-Grafana-Org-Id: 5"`.

**Provenance rule (critical):** to keep these resources API-owned, send the
provisioning calls **WITHOUT** the `X-Disable-Provenance` header. (Adding that
header makes them provenance `""`/none and reintroduces the file-vs-api conflict.)

The Cloud Mission Teams webhook URL (Power Automate cu/29, contains a `sig=`
secret) is **not** stored in this repo. Retrieve it from `your secret manager / Teams webhook notes`
(Cloud Mission) or from the live contact point before you run step 2:

```sh
gfa -H "X-Grafana-Org-Id: 5" http://localhost:3000/api/v1/provisioning/contact-points \
  | python3 -c 'import sys,json;[print(c["settings"].get("url")) for c in json.load(sys.stdin) if c.get("uid")=="ffx17m10i9wqof"]'
```

---

## 1. Folder

Recreate the `network-switches` folder if missing (title **Network Switches**):

```sh
gfa -H "X-Grafana-Org-Id: 5" -H "Content-Type: application/json" \
  -X POST http://localhost:3000/api/folders \
  -d '{"uid":"network-switches","title":"Network Switches"}'
```

## 2. Contact point `cloud-mission-teams` (native teams, Assembly-style)

Set `CLOUD_URL` to the cu/29 webhook (see Prerequisites), then PUT the contact
point. The `title`/`message` are the inlined bodies from
[`cloud-mission-teams-template.tmpl`](./cloud-mission-teams-template.tmpl).

```sh
CLOUD_URL='<paste cu/29 Power Automate URL with sig= here>'

python3 - "$CLOUD_URL" > /tmp/cloud-cp.json <<'PY'
import json,sys
url=sys.argv[1]
title='[{{ .Status | toUpper }}{{ if eq .Status "firing" }}:{{ .Alerts.Firing | len }}{{ end }}] {{ .CommonLabels.alertname }}'
message=(
 "{{ range .Alerts -}}\n"
 '{{ if eq .Status "firing" }}\U0001F525 FIRING{{ else }}\u2705 RESOLVED{{ end }}: {{ .Labels.alertname }}\n'
 "{{ with .Annotations.summary }}{{ . }}\n{{ end -}}\n"
 "{{- with .Annotations.description }}{{ . }}\n{{ end -}}\n"
 "{{- with .Labels.cluster }}cluster: {{ . }}\n{{ end -}}\n"
 "{{- with .Labels.namespace }}namespace: {{ . }}\n{{ end -}}\n"
 "{{- with .Labels.pod }}pod: {{ . }}\n{{ end -}}\n"
 "{{- with .Labels.severity }}severity: {{ . }}\n{{ end -}}\n"
 "{{- with .Labels.team }}team: {{ . }}\n{{ end }}\n{{ end -}}"
)
cp={"uid":"ffx17m10i9wqof","name":"cloud-mission-teams","type":"teams",
    "settings":{"url":url,"title":title,"message":message},
    "disableResolveMessage":False}
# ensure_ascii=False keeps the emoji literal (required: the receivers/test path
# parses via YAML, which rejects \uXXXX surrogate escapes).
print(json.dumps(cp,ensure_ascii=False))
PY

# Create (POST) if it does not exist, or update (PUT /{uid}) if it does.
# Keep it API-owned: DO NOT send X-Disable-Provenance.
gfa -H "X-Grafana-Org-Id: 5" -H "Content-Type: application/json" \
  -X PUT --data @- http://localhost:3000/api/v1/provisioning/contact-points/ffx17m10i9wqof \
  < /tmp/cloud-cp.json
# → HTTP 202 {"message":"contactpoint updated"}
```

(The second contact point `Cloud`/`ffx17sckda41sb` is not referenced by the policy
tree; recreate it the same way only if something still points at it.)

## 3. Notification policy tree (org 5)

Default receiver `cloud-mission-teams` plus three routes (Network Switches folder,
`team=cloud-mission`, `team=network`). Keep API-owned (no `X-Disable-Provenance`):

```sh
cat > /tmp/cloud-policies.json <<'JSON'
{
  "receiver": "cloud-mission-teams",
  "group_by": ["grafana_folder", "alertname"],
  "routes": [
    { "receiver": "cloud-mission-teams", "group_by": ["alertname","instance"],
      "matchers": ["grafana_folder=\"Network Switches\""],
      "group_wait": "30s", "group_interval": "5m", "repeat_interval": "4h" },
    { "receiver": "cloud-mission-teams", "group_by": ["alertname","instance"],
      "matchers": ["team=\"cloud-mission\""],
      "group_wait": "30s", "group_interval": "5m", "repeat_interval": "4h" },
    { "receiver": "cloud-mission-teams", "group_by": ["alertname","instance"],
      "matchers": ["team=\"network\""],
      "group_wait": "30s", "group_interval": "5m", "repeat_interval": "4h" }
  ]
}
JSON

gfa -H "X-Grafana-Org-Id: 5" -H "Content-Type: application/json" \
  -X PUT --data @/tmp/cloud-policies.json \
  http://localhost:3000/api/v1/provisioning/policies
```

## 4. Alert rules (folder Network Switches, 13 rules)

The exported group is [`cloud-mission-alerting-rules.yaml`](./cloud-mission-alerting-rules.yaml)
(`apiVersion: 1`, group `network-nvswitch-cloud`, `orgId: 5`). All rules use
`datasourceUid: victoria-metrics` — ensure that datasource exists in org 5 first
(it is created by `grafana-org-bootstrap`; a chart deploy restores it).

Recreate rules individually via the provisioning API (keep API-owned, no
`X-Disable-Provenance`). Example for one rule — repeat per rule object:

```sh
# Extract each rule from the exported YAML and POST it.
# (Requires yq + jq on a workstation with API access; adjust as needed.)
gfa -H "X-Grafana-Org-Id: 5" -H "Content-Type: application/json" \
  -X POST --data @<(yq -o=json '.groups[0].rules[0]' cloud-mission-alerting-rules.yaml) \
  http://localhost:3000/api/v1/provisioning/alert-rules
```

Alternatively, if you prefer file provisioning for the whole group, place the
YAML under the alerting provisioning dir — **but only after deleting the existing
api-owned rules first** (otherwise Grafana 12 CrashLoops on the api→file
provenance change). The 3 `nw-nv-*` rules are already file-provisioned via
`network-nvswitch-cloud.yml`; the safest fully-GitOps path is to migrate ALL 13
into that file and delete the 10 api-owned copies in the same maintenance window.

### The 13 rules (uid — title — severity)

| uid | title | severity |
|---|---|---|
| nw-nv-loopback | Packet discards due to loopback detection | warning |
| nw-nv-outdiscards | outgoing discards | info |
| nw-nv-stpdiscards | Discards Egress STP filter | warning |
| nwifdown5m | Interfaces went down within 5 minutes | critical |
| nwbonddown | Bond went down | critical |
| nwflaps | Flaps | warning |
| nwfcsphycrc | Interface errors (In/Out) | warning |
| nwprotocarrier | Interface discards elevated | warning |
| nwuptime | Switch down | critical |
| nwfanfail | FAN status not OK | warning |
| nwpsufail | PSU status not OK | warning |
| nwtempwarn | Temperature warning | warning |
| nwtempcrit | Temperature critical | critical |

## 5. Verify

```sh
# Health
microk8s kubectl get pod -n $NS $POD          # expect 2/2 Running, no restarts

# Rules present (expect 13)
gfa -H "X-Grafana-Org-Id: 5" http://localhost:3000/api/v1/provisioning/alert-rules \
  | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))'

# Send a test through the contact point (delivers to the Cloud Teams channel)
python3 - > /tmp/cloud-test.json <<'PY'
import json
cp=json.load(open('/tmp/cloud-cp.json'))
print(json.dumps({
  "receivers":[{"name":"cloud-mission-teams","grafana_managed_receiver_configs":[
    {"uid":"ffx17m10i9wqof","name":"cloud-mission-teams","type":"teams",
     "settings":cp["settings"],"disableResolveMessage":False}]}],
  "alert":{"annotations":{"summary":"recreate test"},
           "labels":{"alertname":"RecreateTest","severity":"critical","team":"cloud-mission"}}
},ensure_ascii=False))
PY
gfa -H "X-Grafana-Org-Id: 5" -H "Content-Type: application/json" \
  -X POST --data @- http://localhost:3000/api/alertmanager/grafana/config/api/v1/receivers/test \
  < /tmp/cloud-test.json
# → HTTP 200, {"...grafana_managed_receiver_configs":[{"...","status":"ok"}]}
```

## Cleanup

```sh
rm -f /tmp/cloud-cp.json /tmp/cloud-policies.json /tmp/cloud-test.json
```
