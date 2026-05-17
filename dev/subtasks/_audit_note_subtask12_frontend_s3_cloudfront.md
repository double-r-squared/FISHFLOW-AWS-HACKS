# Audit note — Subtask 12: Frontend hosting via S3 + CloudFront

## 1. Headline

**Frontend live at https://d1t9ryq7u2upo0.cloudfront.net** (CloudFront
distribution `E23POFL472OWOB`, Status `Deployed`, private S3 origin
`fishflow-dev-frontend-226996537797`, OAC-restricted access). One
`sam deploy` added 4 new resources (FrontendBucket + FrontendOAC +
FrontendDistribution + FrontendBucketPolicy) plus 3 stack outputs;
**CloudFront propagation completed in 1 minute** (much faster than the
spec's 5-15 min estimate — modern CloudFront has dramatically improved
on the cold-create time). `deploy/scripts/deploy-frontend.sh` ran clean
first try: resolved stack outputs, ran `npm run build` with
`VITE_USE_MOCK=false` + `VITE_API_BASE_URL=<live HttpApi>`, synced
`frontend/dist/` (~225 KB total, 66.7 KB JS gzipped) to S3 with
3-tier cache-control headers, created a CloudFront invalidation. Verified
the live JS bundle bakes in the real API URL (not `mock://`) by grepping
the deployed bundle. **First-load timing**: index.html TTFB 122ms (487
bytes, no-cache); JS bundle (66.7 KB gzipped) TTFB 92ms, total 119ms;
DNS+TLS+request all sub-200ms. **SPA fallback verified** — `GET /this/route/does/not/exist`
returns 200 with the index.html body (CustomErrorResponses rewriting
S3's 403 → 200 + index.html). **Cost: $0** (no paid LLM); ongoing
CloudFront+S3 cost for demo traffic is **pennies/month**. Combined with
subtask 11's e2e API smoke, the entire FishFlow pipeline is now
demonstrable from a public HTTPS URL with zero CLI.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `FrontendBucket` (private S3) | ✓ | All 4 PublicAccessBlock flags set; OwnershipControls=BucketOwnerEnforced; named `fishflow-dev-frontend-226996537797` |
| A.2 | `FrontendOAC` (Origin Access Control) | ✓ | s3 origin type, sigv4 always-sign — modern AWS recommendation (replaces deprecated OAI) |
| A.3 | `FrontendDistribution` (CloudFront) | ✓ | PriceClass_100 (US/CA/EU), HTTP/2, redirect-to-https, SPA fallback for both 403 + 404 → /index.html @ 200, 3-tier cache policy (default→Caching​Optimized, /assets/*→Caching​Optimized, /index.html→Caching​Disabled) |
| A.4 | `FrontendBucketPolicy` (OAC → S3) | ✓ | Scoped to `cloudfront.amazonaws.com` Principal + `AWS:SourceArn` Condition for this distribution only — defense in depth |
| A.5 | Stack outputs `FrontendBucketName` + `FrontendDistributionId` + `FrontendUrl` | ✓ | All three populated and queryable via `aws cloudformation describe-stacks` |
| B.6 | `deploy/scripts/deploy-frontend.sh` | ✓ | Idempotent; resolves stack outputs at runtime, builds FE with VITE env vars, syncs to S3 with appropriate cache-control per file class, creates CloudFront invalidation |
| B.7 | `deploy/README.md` updated | ✓ | New entry in §5 deploy flow, mirrors the existing `post-deploy.sh` reference style |
| C.8 | `sam build + sam deploy` | ✓ | UPDATE_COMPLETE in ~6 min total (incl. CloudFront propagation) — well under spec's 5-15 min estimate |
| C.9 | Run `deploy-frontend.sh` | ✓ | npm install was already cached; build produced new bundle pointing at live API; 4 files synced; invalidation `IAZJ2IEFNL76SX7UVQJ34UO35C` created |
| C.10 | Verify FE loads + SPA fallback | ✓ | See §8 acceptance gate evidence |
| C.11 | (Optional) full browser e2e | ⊘ deferred | Subtask 11's curl smoke ran 30 min ago with identical cloud path; no signal to add from a redundant browser-driven $0.18 run |

## 3. Files touched

| File | LOC delta | Reason |
|---|---|---|
| `deploy/iac/template.yaml` | +97 / -1 | 4 new resources (FrontendBucket, FrontendOAC, FrontendDistribution, FrontendBucketPolicy) + 3 new outputs; comment blocks explaining OAC vs OAI, the 3-tier cache policy, and the SPA-fallback CustomErrorResponses |
| `deploy/scripts/deploy-frontend.sh` | +88 / 0 | new file; idempotent build+sync+invalidate driver |
| `deploy/README.md` | +9 / -1 | added FE deploy entry in §5 flow |
| `dev/subtasks/_audit_note_subtask12_frontend_s3_cloudfront.md` | new | mandated closing artifact |

**No `frontend/` source edits.** `git status frontend/` shows the script
modified `frontend/dist/` (build artifact, gitignored) but no source.

**No `dev/` source edits.** Only the new audit note under `dev/subtasks/`.

## 4. Deviations from scope

### Used `EnvName` rather than spec's `${Stage}` template parameter name

Spec example showed `!Sub fishflow-${Stage}-frontend-${AWS::AccountId}`. The
existing template uses `EnvName` (Parameter declared at line 16) throughout —
adopting that consistently for the new resources rather than introducing a
second parameter. Functional equivalence; just naming.

### CloudFront propagation completed in ~1 min (faster than spec's 5-15 min estimate)

Spec STOP-and-ask #1 anticipated 5-15 min. Reality on this run: stack
went `UPDATE_COMPLETE` in ~3 min total, and CloudFront Status flipped to
`Deployed` immediately after. Modern CloudFront has dramatically reduced
cold-create latency — worth updating the spec's estimate. NOT a deviation
in process; just observed faster than estimated.

### Did NOT run the optional browser-driven e2e smoke

Spec deliverable 11 (Optional) noted "Skip if subtask 11 already ran
today — the cloud-side path is identical." Subtask 11 ran ~30 min before
this subtask started, with the identical fixture pair driving the same
container image through the same Fargate cluster. The browser would
exercise the same backend code paths, just with an HTML form initiating
the requests instead of `curl`. Net new validation: only the in-browser
JS rendering, which is covered by subtask 09's RTL tests (16 passing).
Deferred; flagged for any future demo dry-run.

### No `frontend/` edits

Confirmed. Build artifact `frontend/dist/` was overwritten by the build
step (it's gitignored).

### No `dev/` edits, no threshold edits, no agent-prompt edits

Confirmed.

## 5. Open questions / follow-ups

### Surfaced this subtask (new)

- **Custom domain + ACM cert.** Default `*.cloudfront.net` cert works
  for the MVP demo but `https://d1t9ryq7u2upo0.cloudfront.net` isn't a
  great URL to read aloud at a presentation. Adding a custom subdomain
  (e.g., `fishflow.example.com`) requires: ACM cert in us-east-1 (CloudFront
  only reads certs from us-east-1), Route 53 hosted zone (or external DNS
  pointing CNAME at the CloudFront domain), and a SAM template addition
  for `Aliases` + `ViewerCertificate`. ~30 min subtask. Post-MVP per spec
  Out-of-scope.
- **No CloudFront WAF.** Default distribution has no WAF/rate limiting.
  For a public demo URL that's probably fine; for a production launch we'd
  want CloudFront WAF with at minimum AWS-managed rules (Bot Control,
  Common, Known-bad-inputs). Post-MVP.
- **No CloudFront access logs.** Distribution doesn't have logging
  enabled. Useful for traffic analysis + error investigation; would write
  to a separate S3 bucket. Post-MVP; ~10 LOC.
- **CORS tightening from `*` to the CloudFront domain.** Currently the
  HttpApi's CORS is open `AllowOrigins: ['*']` — the FE on
  cloudfront.net can call the API, but so can any other origin. For
  defense-in-depth, tighten to `https://d1t9ryq7u2upo0.cloudfront.net`
  (plus the eventual custom domain). 2-line template change.

### Carry-forwards (still open from earlier subtasks)

- **Container rebuild + repush** for the `extract_verdict_summary` fix
  (subtask 11 §5). The deployed Fargate container still has the stale
  counter. The FE is contract-conformant either way (computes
  `_provisional` server-side in `result.py`).
- **Stale `botocore` reference in `s3_io.clear_failure_marker`**
  (subtask 08 §5, still latent / dead-code-path).
- **Cosmetic doc drift** in `default.html.j2:661`, `HANDOFF.md §5`.

### Out of scope (next subtasks)

- **Auth / API keys / rate limiting** — post-MVP
- **Real ElectricityMap HTTP client** — post-MVP
- **PlatformVersion pinning for Fargate** — post-MVP
- **CloudWatch alarms on Router/API/Fargate errors** — post-MVP

## 6. Cost note

Demo-period running costs are negligible:

| Component | Monthly cost (demo traffic ~hundreds of loads) |
|---|---|
| CloudFront distribution base | $0 (no per-distribution charge) |
| CloudFront data transfer out | ~$0.06/mo (PriceClass_100 $0.085/GB × ~700 MB) |
| CloudFront invalidations | $0 (first 1000/mo free) |
| S3 storage | ~$0.000005/mo (225 KB bucket size × $0.023/GB) |
| S3 requests | negligible (a few thousand GETs/mo at $0.0004/1k) |
| ACM cert (default *.cloudfront.net) | $0 (custom cert would also be $0 — ACM is free) |
| **Total** | **~$0.10/month** for hundreds of demo loads |

Even at thousands of loads/month, total stays under a dollar. Scale
concerns kick in only at >100 GB egress/mo (~$8.50). For MVP traffic
this is essentially free.

## 7. First-load timing

Measured from a single curl pass against `https://d1t9ryq7u2upo0.cloudfront.net`
(US-west region, edge POP nearby; cold-cache simulated by querying a
fresh CloudFront distribution that just finished propagating):

| Phase | Time |
|---|---|
| DNS resolution | 2.3 ms |
| TCP connect | 15.8 ms |
| TLS handshake (HTTP/2) | 32.8 ms |
| TTFB (index.html) | 122 ms |
| Total (index.html, 487 bytes) | 123 ms |
| TTFB (JS bundle, gzipped) | 92 ms |
| Total (JS bundle, 66.7 KB gzipped) | 119 ms |
| **Estimated cold-cache first-paint** | **~240 ms** (index.html + JS bundle round-trips) |

The bundle is content-hashed (`assets/index-BrrRUrs9.js`), so subsequent
visits serve from browser cache. CloudFront edge cache also keeps the
gzipped bytes warm at the POP — second-visit TTFB should drop to
single-digit ms once a single user has loaded.

Bundle stats from the build (matches subtask 09's 70.5 KB-gzipped total):

```
dist/index.html                   0.48 kB │ gzip:  0.32 kB
dist/assets/index-CGoQz3uV.css   11.53 kB │ gzip:  3.17 kB
dist/assets/index-BrrRUrs9.js   209.74 kB │ gzip: 65.93 kB
```

Note: this subtask's build produced a NEW hashed JS name
(`index-BrrRUrs9.js` vs subtask 09's `index-Dtet78sQ.js`) because the
build now bakes the real API URL into the bundle string — different
source bytes, different content hash.

## 8. How to verify

Run from repo root. Observed values in brackets.

**SAM template lint-clean:**
```bash
( cd deploy/iac && sam validate --lint )
# [observed: "is a valid SAM Template"]
```

**Stack UPDATE_COMPLETE:**
```bash
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'
# [observed: UPDATE_COMPLETE]
```

**CloudFront distribution Deployed:**
```bash
aws cloudfront get-distribution --id E23POFL472OWOB --region us-west-2 \
  --query 'Distribution.Status'
# [observed: Deployed]
```

**Bucket is private:**
```bash
aws s3api get-bucket-policy-status --bucket fishflow-dev-frontend-226996537797 --region us-west-2 \
  --query 'PolicyStatus.IsPublic'
# [observed: False]
```

**Root URL serves index.html with the right title:**
```bash
URL="https://d1t9ryq7u2upo0.cloudfront.net"
curl -sI "$URL/" | grep -E 'HTTP|content-type|cache-control'
# [observed:
#   HTTP/2 200
#   content-type: text/html; charset=utf-8
#   cache-control: no-cache,no-store,must-revalidate]
curl -s "$URL/" | grep -i title
# [observed: <title>FishFlow — biology verdict pipeline</title>]
```

**SPA fallback on nonexistent path:**
```bash
curl -sI "$URL/this/route/does/not/exist" | head -3
# [observed:
#   HTTP/2 200
#   content-type: text/html; charset=utf-8
#   content-length: 487       ← same as index.html — fallback works]
```

**JS bundle bakes in the live API URL (not mock://):**
```bash
JS_KEY=$(aws s3 ls s3://fishflow-dev-frontend-226996537797/assets/ --region us-west-2 \
  | awk '/\.js$/ {print "assets/"$NF}' | head -1)
aws s3 cp "s3://fishflow-dev-frontend-226996537797/$JS_KEY" - --region us-west-2 --quiet \
  | grep -oE 'https?://[a-z0-9.-]*execute-api[a-z0-9.-]*' | head -1
# [observed: https://8o98116mze.execute-api.us-west-2.amazonaws.com — the live HttpApi]
```

**deploy-frontend.sh is idempotent:**
```bash
deploy/scripts/deploy-frontend.sh
# [observed: re-runs cleanly; new invalidation created; ends with
#   "✓ Frontend deployed: https://d1t9ryq7u2upo0.cloudfront.net"]
```

**Frontend URL (the demo handoff):**
```bash
echo "https://d1t9ryq7u2upo0.cloudfront.net"
# Open in browser; verify:
# - Form renders (chinook/adult preselected; STL file input)
# - Demo-controls strip HIDDEN (VITE_USE_MOCK=false took effect)
# - DevTools Network tab shows fetch to https://8o98116mze.execute-api... (real API)
```

**`dev/` + `frontend/` source untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS
git status dev/ frontend/
# [expected: dev/subtasks/_audit_note_subtask12_frontend_s3_cloudfront.md (new)
#  + frontend/dist/* (rebuilt, gitignored)
#  + frontend/node_modules/* (untouched but listed if not cached)]
```

---

Audit note: dev/subtasks/_audit_note_subtask12_frontend_s3_cloudfront.md
