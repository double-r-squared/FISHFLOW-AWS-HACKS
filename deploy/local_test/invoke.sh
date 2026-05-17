#!/usr/bin/env bash
# Convenience wrapper for `sam local invoke` against the v1 handlers.
#
# Usage:
#   deploy/local_test/invoke.sh router         # S3 event → Router Lambda
#   deploy/local_test/invoke.sh upload-url     # POST /requests
#   deploy/local_test/invoke.sh result         # GET /requests/{id}/result
#
# The Fargate pipeline entrypoint runs as a container, not a Lambda — test
# it with `docker run` against the built fishflow-pipeline image instead of
# this script.
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "usage: $0 <handler>"
  echo "  handler ∈ {router, upload-url, result}"
  exit 1
fi

case "$1" in
  router)     fn="RouterFunction"     event="router_s3_event.json" ;;
  upload-url) fn="UploadUrlFunction"  event="api_upload_url.json" ;;
  result)     fn="ResultFunction"     event="api_result.json" ;;
  *) echo "unknown handler: $1" >&2; exit 2 ;;
esac

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
event_path="$repo_root/deploy/local_test/events/$event"

if [ ! -f "$event_path" ]; then
  echo "event fixture missing: $event_path" >&2
  exit 3
fi

cd "$repo_root/deploy/iac"
exec sam local invoke "$fn" -e "$event_path"
