# Subtask 12 — Frontend hosting via S3 + CloudFront

- **Role:** AWS agent
- **Estimated cost:** $0 paid LLM. ~$0.01/month CloudFront base + S3 storage + traffic (negligible for hackathon).
- **Estimated effort:** 45-60 min (SAM additions + script + first deploy + smoke).

## Goal

Add a private S3 bucket + CloudFront distribution to the existing SAM
stack to host the FE bundle from subtask 09 (`frontend/dist/`). After this
subtask lands: a single CloudFront URL serves the FE with HTTPS, edge
caching, and a managed cert. The FE talks to the existing HttpApi via
its `VITE_API_BASE_URL` env var (baked in at build time). One `sam deploy`
+ one `deploy/scripts/deploy-frontend.sh` invocation = full demo URL ready.

After this subtask lands, **the demo URL is public + presentable.**
Combined with subtask 11's e2e API smoke, the whole pipeline is
user-driveable from a browser.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No edits to `frontend/` source. The agent
  consumes `frontend/dist/` as a build artifact; if it doesn't exist, run
  `cd frontend && npm install && npm run build` from inside the deploy
  script (don't edit the FE).
- **Private S3 bucket** — never public-read. Use CloudFront Origin Access
  Control (OAC; modern AWS recommendation, replaces deprecated OAI).
- **HTTPS only** — CloudFront's default `*.cloudfront.net` cert is fine
  for MVP. Custom domain + ACM cert is post-MVP.
- **No SAM-template edits outside the new resources block** unless
  documented (don't refactor existing resources). One config gap that
  requires touching existing resources: surface via STOP-and-ask.
- **Cache policy:**
  - `assets/*` (content-hashed by Vite): long TTL (1 year), public, immutable
  - `index.html`: no-cache (must-revalidate to pick up new deploys)
  - Other paths: default-deny → 404 (no proxying anywhere)
- **No changes to existing CORS** — backend API stays open `*` for MVP.
  CloudFront origin is just static files; no cross-origin questions.
- **FE bundle MUST point at the real API at build time.** Build with
  `VITE_USE_MOCK=false` + `VITE_API_BASE_URL=<live-HttpApi-URL>`. Static
  hosting doesn't have runtime env, so the URL is baked into the JS.

## STOP-and-ask triggers

1. **CloudFront distribution creation lead time.** First-time create can
   take 5-15 min (CloudFront propagating to edge POPs). Don't poll
   continuously; document the wait + check completion at the end of the
   deploy. STOP-and-ask if it exceeds 30 min — that's a real anomaly.
2. **OAC vs OAI choice.** Default to OAC (modern). If for some reason
   the agent thinks OAI is needed, STOP and document why.
3. **Cache policy choice.** Spec specifies the three tiers above. If the
   agent thinks a fourth tier is needed (e.g., service-worker file with
   medium TTL), STOP and ask.
4. **FE build env-var injection.** The deploy script needs to set
   `VITE_USE_MOCK=false` + `VITE_API_BASE_URL=<live-api>` before running
   `npm run build`. If the existing scaffold doesn't honor build-time
   env vars correctly, STOP and surface.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §8
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask09_frontend_scaffold.md` — esp. §6 (bundle size) and §7 (mock-to-real swap procedure)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/README.md` — npm scripts + env-var contract
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — the SAM stack you're adding to
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/README.md` — for the §5 deploy procedure (you'll add to it)

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — SAM template additions

1. **Add `FrontendBucket`** — private S3 bucket:
   ```yaml
   FrontendBucket:
     Type: AWS::S3::Bucket
     Properties:
       BucketName: !Sub fishflow-${Stage}-frontend-${AWS::AccountId}
       PublicAccessBlockConfiguration:
         BlockPublicAcls: true
         BlockPublicPolicy: true
         IgnorePublicAcls: true
         RestrictPublicBuckets: true
       OwnershipControls:
         Rules: [{ObjectOwnership: BucketOwnerEnforced}]
   ```

2. **Add `FrontendOriginAccessControl`** — modern OAC:
   ```yaml
   FrontendOAC:
     Type: AWS::CloudFront::OriginAccessControl
     Properties:
       OriginAccessControlConfig:
         Name: !Sub fishflow-${Stage}-frontend-oac
         OriginAccessControlOriginType: s3
         SigningBehavior: always
         SigningProtocol: sigv4
   ```

3. **Add `FrontendDistribution`** — CloudFront with index/error → SPA fallback:
   ```yaml
   FrontendDistribution:
     Type: AWS::CloudFront::Distribution
     Properties:
       DistributionConfig:
         Enabled: true
         DefaultRootObject: index.html
         PriceClass: PriceClass_100   # US, Canada, Europe — cheapest
         HttpVersion: http2
         Origins:
           - Id: FrontendBucketOrigin
             DomainName: !GetAtt FrontendBucket.RegionalDomainName
             S3OriginConfig:
               OriginAccessIdentity: ''
             OriginAccessControlId: !GetAtt FrontendOAC.Id
         DefaultCacheBehavior:
           TargetOriginId: FrontendBucketOrigin
           ViewerProtocolPolicy: redirect-to-https
           AllowedMethods: [GET, HEAD, OPTIONS]
           CachedMethods: [GET, HEAD]
           Compress: true
           CachePolicyId: 658327ea-f89d-4fab-a63d-7e88639e58f6  # CachingOptimized managed policy
         CacheBehaviors:
           - PathPattern: /assets/*
             TargetOriginId: FrontendBucketOrigin
             ViewerProtocolPolicy: redirect-to-https
             AllowedMethods: [GET, HEAD]
             Compress: true
             CachePolicyId: 658327ea-f89d-4fab-a63d-7e88639e58f6  # CachingOptimized
           - PathPattern: /index.html
             TargetOriginId: FrontendBucketOrigin
             ViewerProtocolPolicy: redirect-to-https
             AllowedMethods: [GET, HEAD]
             Compress: true
             CachePolicyId: 4135ea2d-6df8-44a3-9df3-4b5a84be39ad  # CachingDisabled managed policy
         CustomErrorResponses:
           # SPA fallback: any 403/404 from S3 returns index.html with 200 so
           # client-side routing works
           - ErrorCode: 403
             ResponseCode: 200
             ResponsePagePath: /index.html
           - ErrorCode: 404
             ResponseCode: 200
             ResponsePagePath: /index.html
   ```

4. **Add `FrontendBucketPolicy`** — let CloudFront OAC read the bucket:
   ```yaml
   FrontendBucketPolicy:
     Type: AWS::S3::BucketPolicy
     Properties:
       Bucket: !Ref FrontendBucket
       PolicyDocument:
         Statement:
           - Sid: AllowCloudFrontOAC
             Effect: Allow
             Principal:
               Service: cloudfront.amazonaws.com
             Action: s3:GetObject
             Resource: !Sub ${FrontendBucket.Arn}/*
             Condition:
               StringEquals:
                 AWS:SourceArn: !Sub arn:aws:cloudfront::${AWS::AccountId}:distribution/${FrontendDistribution}
   ```

5. **Add SAM stack outputs:**
   ```yaml
   FrontendBucketName:
     Value: !Ref FrontendBucket
   FrontendDistributionId:
     Value: !Ref FrontendDistribution
   FrontendUrl:
     Description: HTTPS URL for the frontend
     Value: !Sub https://${FrontendDistribution.DomainName}
   ```

### Group B — Deploy script

6. **Write `deploy/scripts/deploy-frontend.sh`** — idempotent build + sync
   + invalidation:
   ```bash
   #!/usr/bin/env bash
   # Build the FE bundle pointing at the deployed HttpApi, sync to S3,
   # invalidate CloudFront. Safe to re-run.
   set -euo pipefail

   STACK_NAME=${1:-fishflow-dev}
   REGION=${AWS_REGION:-us-west-2}
   REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

   # 1. Resolve stack outputs we need
   echo "→ Resolving stack outputs for $STACK_NAME"
   read API_URL FRONTEND_BUCKET DIST_ID < <(
     aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
       --query 'Stacks[0].Outputs[?OutputKey==`HttpApiEndpoint` || OutputKey==`FrontendBucketName` || OutputKey==`FrontendDistributionId`].[OutputKey,OutputValue]' \
       --output text | sort | awk '{print $2}' | paste -sd' ' -
   )
   echo "   API:           $API_URL"
   echo "   Bucket:        $FRONTEND_BUCKET"
   echo "   DistributionId: $DIST_ID"

   # 2. Build the FE pointing at the live API
   echo "→ Building frontend with VITE_API_BASE_URL=$API_URL"
   pushd "$REPO_ROOT/frontend" >/dev/null
   if [[ ! -d node_modules ]]; then
     npm install
   fi
   VITE_USE_MOCK=false VITE_API_BASE_URL="$API_URL" npm run build
   popd >/dev/null

   # 3. Sync to S3
   echo "→ Syncing dist/ → s3://$FRONTEND_BUCKET/"
   aws s3 sync "$REPO_ROOT/frontend/dist/" "s3://$FRONTEND_BUCKET/" \
     --delete --region "$REGION" \
     --cache-control "public,max-age=31536000,immutable" \
     --exclude "index.html"
   # index.html gets no-cache; sync separately so it overwrites the above
   aws s3 cp "$REPO_ROOT/frontend/dist/index.html" "s3://$FRONTEND_BUCKET/index.html" \
     --cache-control "no-cache,no-store,must-revalidate" \
     --content-type "text/html; charset=utf-8" \
     --region "$REGION"

   # 4. Invalidate
   echo "→ Invalidating CloudFront distribution $DIST_ID"
   inv_id=$(aws cloudfront create-invalidation \
     --distribution-id "$DIST_ID" \
     --paths '/*' \
     --query 'Invalidation.Id' --output text)
   echo "   invalidation: $inv_id (typically completes in 2-5 min)"

   # 5. Surface the URL
   URL=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
     --query 'Stacks[0].Outputs[?OutputKey==`FrontendUrl`].OutputValue' --output text)
   echo "✓ Frontend deployed: $URL"
   ```
   Mark executable: `chmod +x deploy/scripts/deploy-frontend.sh`.

7. **Update `deploy/README.md`** — add a §6 (or end-of-§5) entry pointing
   at `deploy-frontend.sh` for the FE deploy step, in the same style as
   subtask 10's `post-deploy.sh` reference.

### Group C — Deploy and verify

8. **`sam build && sam deploy`** to land the new resources. First CloudFront
   create takes 5-15 minutes; expect the deploy to take longer than usual.
   Stack should reach `UPDATE_COMPLETE`.

9. **Run `deploy/scripts/deploy-frontend.sh`** to ship the FE bundle.

10. **Verify the frontend loads + talks to the API:**
    ```bash
    URL=$(aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
      --query 'Stacks[0].Outputs[?OutputKey==`FrontendUrl`].OutputValue' --output text)
    echo "Frontend at: $URL"

    # Curl the root — should return index.html
    curl -sI "$URL/" | head -5
    # expected: HTTP/2 200, content-type text/html

    # Curl a non-existent path — should return index.html (SPA fallback)
    curl -sI "$URL/some/spa/route" | head -5
    # expected: HTTP/2 200, content-type text/html

    # Open in browser; verify:
    # - Form renders
    # - VITE_USE_MOCK=false took effect (DemoControls strip is HIDDEN)
    # - Network tab shows requests going to the real API host (not the mock://)
    ```

11. **(Optional) End-to-end via the browser**: pick chinook/adult, upload
    `dev/examples/byom_sketch_input.json` + `dev/meshes/.../sketch-2.stl`,
    wait ~3-4 min for the verdict. Costs ~$0.18 (same as subtask 11).
    Skip if subtask 11 already ran today — the cloud-side path is
    identical.

## Tests

No new unit tests (FE tests already in subtask 09; backend tests in
subtasks 06-10). Acceptance is the live FE-loads-and-talks-to-API smoke.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. SAM template lint-clean
( cd deploy/iac && sam validate --lint )

# 2. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'

# 3. CloudFront distribution Deployed
aws cloudfront list-distributions --region us-west-2 \
  --query 'DistributionList.Items[?contains(Origins.Items[0].DomainName,`fishflow-dev-frontend`)].[Id, Status, DomainName]' \
  --output table
# expected: at least one row with Status=Deployed

# 4. Bucket exists + private
aws s3api get-bucket-policy-status --bucket fishflow-dev-frontend-226996537797 --region us-west-2 \
  --query 'PolicyStatus.IsPublic'
# expected: false

# 5. deploy-frontend.sh runs successfully (idempotent re-run is OK)
deploy/scripts/deploy-frontend.sh

# 6. CloudFront URL serves the FE
URL=$(aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].Outputs[?OutputKey==`FrontendUrl`].OutputValue' --output text)
curl -s "$URL/" | grep -i fishflow
# expected: HTML containing the <title> from index.html

# 7. SPA fallback works
curl -sI "$URL/this/route/does/not/exist" | head -3
# expected: HTTP/2 200 (CloudFront serves index.html via CustomErrorResponses)
```

## Out of scope (next subtasks)

- **Custom domain + ACM cert** — post-MVP. Default `*.cloudfront.net`
  works for demo.
- **CORS tightening to FE domain** — post-MVP. The API's `*` allow-list
  works.
- **Auth / user accounts** — post-MVP.
- **Real-time pipeline status via WebSocket / SSE** — future enhancement.
- **vtk.js viewer for velocity-field interaction** — future.
- **Per-step backend status tracking** (DynamoDB) — future; subtask 09's
  elapsed-time heuristic suffices for MVP.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask12_frontend_s3_cloudfront.md`.

Required sections:

1. **Headline** — CloudFront URL + status (Deployed), first-load smoke
   result, total deploy wall-clock.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason. Expected:
   `deploy/iac/template.yaml` (resources added), `deploy/scripts/deploy-frontend.sh`
   (new), `deploy/README.md` (deploy procedure updated).
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named (custom domain,
   CORS tightening, log retention).
6. **Cost note** — actual CloudFront base + S3 storage estimate for the
   demo period (typically pennies).
7. **First-load timing** — TTFB + bundle download + first-contentful-paint
   if measurable (from `curl -w` or browser devtools).
8. **How to verify** — acceptance-gate block with observed output, plus
   the CloudFront URL itself.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask12_frontend_s3_cloudfront.md`.
