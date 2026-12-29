#!/usr/bin/env bash
# The web version's logs, newest last. Google keeps them for 30 days.
#   tools/logs.sh [since: 1h, 2d] [errors]
set -euo pipefail
P=$(gh variable get GCP_PROJECT); F='resource.type="cloud_run_revision" AND resource.labels.service_name="content-desk"'
[ "${2:-}" = errors ] && F="$F AND severity>=WARNING"
gcloud logging read "$F" --project "$P" --freshness "${1:-1h}" --limit 500 --order desc --format json |
  python3 -c 'import json,sys
for e in reversed(json.load(sys.stdin)):
    j, h = e.get("jsonPayload", {}), e.get("httpRequest") or {}
    more = " ".join(f"{k}={v}" for k, v in j.items() if k != "message")
    print(e["timestamp"][:19], e.get("severity", "")[:5].ljust(5), h.get("status", ""), h.get("requestMethod", ""), h.get("requestUrl", "").split("?")[0], j.get("message") or e.get("textPayload", ""), more)'
