# FishFlow deploy/ — AWS cloud architecture

This folder packages the FishFlow biology pipeline (`dev/`) for AWS. Owned by
the **AWS agent** role (`dev/knowledge/agents/aws/aws.md`). All cloud-specific
code, infrastructure-as-code, packaging, and local-test harness lives here.

**Hard rule:** nothing in `deploy/` ever edits `dev/` business logic. If a
handler needs a function signature `dev/` doesn't expose, the refactor belongs
in `dev/` (biology drafting or generalist role).

---

## 1. v1 architecture (MVP)

Single region (us-west-2). Router Lambda dispatches each request to a Fargate
task running the OpenFOAM container, which executes the full pipeline inline.

```
Client ──▶ POST /requests (HTTP API)
              │  returns request_id + 2 presigned S3 PUT URLs
              ▼
Client ──▶ uploads sketch.stl + input.json directly to S3-in
              │  (.stl arrival triggers Router Lambda)
              ▼
   ┌──────────────────────────────────────────────────┐
   │ Router Lambda (us-west-2, ~256 MB, ~2-5s)        │
   │  1. read input.json to extract species/life_stage │
   │  2. query ElectricityMap latest carbon intensity  │
   │  3. write _meta.json next to inputs               │
   │  4. ecs.run_task() → Fargate                      │
   └──────────────────┬───────────────────────────────┘
                      ▼
   ┌──────────────────────────────────────────────────┐
   │ Fargate task (us-west-2, OpenFOAM container)     │
   │  1. translate ─▶ OpenRouter (~$0.02 LLM)         │
   │  2. mesh       — BYOM + OpenFOAM                 │
   │  3. solve      — foamRun (incompressibleFluid)   │
   │  4. render     — foamToVTK + matplotlib          │
   │  5. assess   ─▶ OpenRouter (~$0.05 LLM)          │
   │  6. report     — Jinja → WeasyPrint PDF          │
   │  → upload report.pdf + assess.json + _run_meta.json
   └──────────────────┬───────────────────────────────┘
                      ▼
            S3-out (us-west-2, durable)
                      │
Client ──▶ GET /requests/{id}/result
              returns verdict + presigned download URL
```

## 2. v2 (deferred — post-MVP)

Cross-region carbon-aware routing. Router queries ElectricityMap forecast for
N candidate regions, picks the greenest, launches the Fargate task there. Same
container artifact deployed to multiple regional ECR repos.

## 3. Stack: AWS SAM

**Decision: AWS SAM** — `iac/template.yaml`.

- First-class HttpApi, Lambda, and ECS resource types.
- `sam local invoke` for handler-level testing.
- One YAML template; no separate state file or DSL toolchain.

## 4. Folder layout

```
deploy/
├── README.md                          ← this file
├── api/
│   └── contract.yaml                  ← OpenAPI 3.x — web_dev consumes
├── containers/
│   ├── openfoam.Dockerfile            ← Fargate pipeline image
│   └── README.md
├── handlers/
│   ├── common/                        ← s3_io, metrics, secrets (shared)
│   ├── router/handler.py              ← S3 event → ecs.run_task()
│   ├── api/upload_url.py              ← POST /requests
│   ├── api/result.py                  ← GET /requests/{id}/result
│   └── pipeline/run.py                ← Fargate container entrypoint
├── iac/
│   ├── template.yaml                  ← SAM template
│   └── samconfig.toml                 ← SAM CLI config (region: us-west-2)
├── scheduler/
│   └── electricitymap_client.py       ← thin ElectricityMap API client
└── local_test/
    ├── README.md
    ├── invoke.sh                      ← `sam local invoke` wrapper
    └── events/                        ← canned fixtures (S3 + HTTP API)
```

## 5. Deploy flow

```bash
cd deploy/iac

# First time:
sam deploy --guided --stack-name fishflow-dev
# region us-west-2 is already in samconfig.toml; --guided walks you
# through the rest (CAPABILITY_IAM acknowledgement, deploy bucket, etc.)

# Wire S3 → Router notification (one-time post-deploy step).
# SAM can't auto-attach the notification when both bucket and function
# live in the same template — this is the canonical two-phase workaround.
ACCT=$(aws sts get-caller-identity --query Account --output text)
ROUTER_ARN=$(aws cloudformation describe-stack-resource \
  --stack-name fishflow-dev --logical-resource-id RouterFunction \
  --region us-west-2 --query 'StackResourceDetail.PhysicalResourceId' --output text \
  | xargs -I {} aws lambda get-function --function-name {} --region us-west-2 \
  --query 'Configuration.FunctionArn' --output text)
aws s3api put-bucket-notification-configuration \
  --region us-west-2 \
  --bucket fishflow-dev-inputs-$ACCT \
  --notification-configuration "{
    \"LambdaFunctionConfigurations\": [{
      \"Events\": [\"s3:ObjectCreated:*\"],
      \"LambdaFunctionArn\": \"$ROUTER_ARN\",
      \"Filter\": {\"Key\": {\"FilterRules\": [
        {\"Name\": \"prefix\", \"Value\": \"inputs/\"},
        {\"Name\": \"suffix\", \"Value\": \"sketch.stl\"}
      ]}}
    }]
  }"

# Build + push the Fargate container image to the ECR repo the deploy created.
aws ecr get-login-password --region us-west-2 | \
  docker login --username AWS --password-stdin \
  $ACCT.dkr.ecr.us-west-2.amazonaws.com
docker build -f deploy/containers/openfoam.Dockerfile -t fishflow-pipeline:dev .
docker tag fishflow-pipeline:dev $ACCT.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest
docker push $ACCT.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest

# Subsequent deploys:
sam build && sam deploy
```

## 6. Secrets (populate after first deploy creates the Secrets Manager entries)

OpenRouter + ElectricityMap keys go into AWS Secrets Manager. Never in env
vars, never in the container image (aws.md §10 hard constraint).

```bash
# OpenRouter — read silently from stdin, doesn't echo, doesn't go in history
read -rs OPENROUTER_KEY && \
aws secretsmanager create-secret \
  --region us-west-2 \
  --name fishflow/llm/openrouter \
  --secret-string "$OPENROUTER_KEY" \
&& unset OPENROUTER_KEY

read -rs EMAP_KEY && \
aws secretsmanager create-secret \
  --region us-west-2 \
  --name fishflow/electricitymap/api_key \
  --secret-string "$EMAP_KEY" \
&& unset EMAP_KEY
```

If the secrets already exist from a prior run, use `put-secret-value` instead
of `create-secret` (same flags, different verb).

## 7. CloudWatch metrics

Per aws.md §6 + §11.2, every per-request metric MUST carry `species`,
`life_stage`, and `scaffold_state` dimensions. The Fargate task emits these
from each step's wrapping code via `deploy/handlers/common/metrics.py`.

Primary metric: `FishFlow/PipelineStep × WallClockSeconds × Step` for
right-sizing the Fargate task CPU/memory after first 24h of traffic.

## 8. Biology invariants the cloud layer preserves

(Full list: `aws.md §11`.) Specifically:

1. `assess.json` is written to the long-retention `s3://<output_bucket>/outputs/<request_id>/`
   prefix, NOT to anything subject to lifecycle aging.
2. Every CloudWatch metric carries species + life_stage + scaffold_state.
3. The Fargate entrypoint validates input.json against
   `dev/fishflow/translate/user_parameters_schema.py` and fails fast if any
   retired geometric field (`slot_width_m`, `pool_length_m`, `pool_width_m`,
   `pool_count`) appears. The result endpoint surfaces the validation error
   as 500.
4. All three verdict states (FISH_FRIENDLY / MARGINAL / NOT_FISH_FRIENDLY)
   return HTTP 200 from `/result`. No collapsing into 4xx.
5. No admin endpoint mutates thresholds.json. Such an endpoint requires
   biology-role coordination before being added.
6. `_provisional` flags + per-driver `location_hint` (including `(*...)`
   asterisks) pass through verbatim in any aggregated reporting.

## 9. Frontend integration (decoupled)

The architecture is intentionally frontend-agnostic. The web_dev agent builds
the frontend in `frontend/` (per HANDOFF.md §3) and consumes only:

1. **The API base URL** — the `HttpApiEndpoint` output from `sam deploy`
   (`https://<api-id>.execute-api.us-west-2.amazonaws.com/dev`).
2. **The OpenAPI contract** — `deploy/api/contract.yaml` is the single
   source of truth for request/response shapes. Treat it as a stable
   interface; deploy/ does not change it without coordinating with web_dev.

CORS is open (`AllowOrigins: ['*']`) in v1 so the frontend can develop
against a deployed dev stack from any localhost port. Lock down to the
frontend's deployed hostname in production.

Browser flow:
1. JS calls `POST /requests` with `{species, life_stage}`.
2. JS receives `{request_id, stl_upload_url, input_json_upload_url}`.
3. JS uploads input.json then sketch.stl via the presigned PUT URLs
   (direct S3, bypassing the API — handles big STLs).
4. JS polls `GET /requests/{request_id}/result` (e.g., every 5s) until 200.
5. JS receives `{verdict, report_url, assess_url, carbon_intensity, ...}`
   and renders the verdict + offers the PDF download.

No part of the frontend needs to know Lambda, Fargate, OpenFOAM, or S3
exists. The deploy/ layer is the only thing that has to change if we
move the backend off AWS.

## 10. Status

- [x] Scaffolding (router + pipeline + api handlers, SAM template, container Dockerfile, local-test harness)
- [x] OpenAPI v0.2 contract (`api/contract.yaml`) — single-region MVP shape
- [x] Region locked: **us-west-2** (Oregon)
- [x] MVP safety-net budget alarms: $15/mo LLM, $40/mo total
- [x] AWS CLI + SAM CLI verified; IAM user has AdministratorAccess
- [x] Secrets Manager populated (OpenRouter + ElectricityMap)
- [x] SAM template lint-clean; CORS open for frontend
- [ ] First `sam deploy --guided` to create the dev stack
- [ ] Post-deploy: attach S3 notification (`put-bucket-notification-configuration`)
- [ ] Build + push OpenFOAM container image to ECR
- [ ] Wire handler + entrypoint stubs to real implementations
- [ ] First end-to-end test against real S3 + Fargate
- [ ] CloudWatch dashboard + alarms-as-code
- [ ] v2: cross-region carbon routing
