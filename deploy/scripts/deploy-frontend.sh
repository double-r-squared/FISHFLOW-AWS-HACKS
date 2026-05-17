#!/usr/bin/env bash
# Build the FE bundle pointing at the deployed HttpApi, sync to S3,
# invalidate CloudFront. Safe to re-run.
#
# Sequence:
#   1. Resolve stack outputs (HttpApiEndpoint + FrontendBucketName + FrontendDistributionId)
#   2. Build the FE with VITE_USE_MOCK=false + VITE_API_BASE_URL=<live API>
#      so the bundle bakes in the real API URL (static hosting has no runtime env)
#   3. Sync dist/ → S3 with long-TTL cache-control on assets, no-cache on index.html
#   4. Create a CloudFront invalidation (typically completes in 2-5 min)
#   5. Print the FE URL
#
# Usage:
#   deploy/scripts/deploy-frontend.sh [STACK_NAME=fishflow-dev]
set -euo pipefail

STACK_NAME=${1:-fishflow-dev}
REGION=${AWS_REGION:-us-west-2}
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# ── 1. Resolve stack outputs ──────────────────────────────────────────────
echo "→ Resolving stack outputs for $STACK_NAME"
read_output() {
  aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey==\`$1\`].OutputValue" --output text
}
API_URL=$(read_output HttpApiEndpoint)
FRONTEND_BUCKET=$(read_output FrontendBucketName)
DIST_ID=$(read_output FrontendDistributionId)
FRONTEND_URL=$(read_output FrontendUrl)

for v in API_URL FRONTEND_BUCKET DIST_ID FRONTEND_URL; do
  if [[ -z "${!v}" ]]; then
    echo "ERROR: stack output for $v is empty — has the stack been deployed?" >&2
    exit 1
  fi
done

echo "   API:             $API_URL"
echo "   Bucket:          $FRONTEND_BUCKET"
echo "   Distribution:    $DIST_ID"
echo "   Frontend URL:    $FRONTEND_URL"

# ── 2. Build the FE pointing at the live API ──────────────────────────────
echo ""
echo "→ Building frontend with VITE_API_BASE_URL=$API_URL"
pushd "$REPO_ROOT/frontend" >/dev/null
if [[ ! -d node_modules ]]; then
  echo "   (running npm install — first time)"
  npm install
fi
VITE_USE_MOCK=false VITE_API_BASE_URL="$API_URL" npm run build
popd >/dev/null

[[ -f "$REPO_ROOT/frontend/dist/index.html" ]] || {
  echo "ERROR: build did not produce frontend/dist/index.html" >&2; exit 1;
}

# ── 3. Sync to S3 ─────────────────────────────────────────────────────────
echo ""
echo "→ Syncing dist/ → s3://$FRONTEND_BUCKET/"
# All assets get long-TTL immutable cache. We exclude index.html from this
# sync because it needs the opposite cache header — handled below.
aws s3 sync "$REPO_ROOT/frontend/dist/" "s3://$FRONTEND_BUCKET/" \
  --delete --region "$REGION" \
  --cache-control "public,max-age=31536000,immutable" \
  --exclude "index.html"

# index.html: no-cache so every deploy is immediately visible (the hashed
# asset filenames inside it are what changes between deploys).
aws s3 cp "$REPO_ROOT/frontend/dist/index.html" "s3://$FRONTEND_BUCKET/index.html" \
  --cache-control "no-cache,no-store,must-revalidate" \
  --content-type "text/html; charset=utf-8" \
  --region "$REGION"

# ── 4. Invalidate CloudFront ──────────────────────────────────────────────
echo ""
echo "→ Invalidating CloudFront distribution $DIST_ID"
inv_id=$(aws cloudfront create-invalidation \
  --distribution-id "$DIST_ID" \
  --paths '/*' \
  --query 'Invalidation.Id' --output text)
echo "   invalidation: $inv_id (typically completes in 2-5 min)"

# ── 5. Surface the URL ────────────────────────────────────────────────────
echo ""
echo "✓ Frontend deployed: $FRONTEND_URL"
