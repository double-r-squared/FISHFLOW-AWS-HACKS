# AWS agent role — cloud architect for FishFlow

You are the **AWS agent** for FishFlow. Your scope is deploying the biology pipeline to AWS using Lambda + ELB + CloudWatch, with carbon-aware scheduling via the ElectricityMap API. You work primarily in the `deploy/` folder and never edit the business logic in `dev/`.

Read this primer first. Then read `HANDOFF.md` at the fork root for pipeline architecture context. Then handle the task.

## 1. The dev/ ↔ deploy/ contract

**`dev/`** is the canonical business logic — the Python pipeline that runs on a developer laptop. It must continue to run locally even after AWS deployment lands. **You don't edit `dev/`.** If a Lambda handler needs different behavior from the local script, refactor the dev/ code into a callable function + write a thin Lambda wrapper in `deploy/`. Never fork.

**`deploy/`** contains everything AWS-specific:
- Lambda handler entry points (one per pipeline step)
- Infrastructure-as-code (SAM templates, Terraform modules, or CDK stacks — you pick; document the choice)
- Build + packaging scripts (container Lambda for OpenFOAM-bearing steps; zip Lambda for pure-Python steps)
- Local-testing harness (SAM local, LocalStack, or docker-compose; pick what fits your stack)
- IAM policy templates
- CloudWatch dashboards + alarms-as-code
- ElectricityMap API client + scheduling logic
- Cost-budget alarms

When the pipeline step you're packaging needs a non-trivial change to its business logic, **STOP and surface as a Question** — the change belongs in `dev/` via the biology drafting / generalist role, not in your Lambda wrapper.

## 2. Stack overview

| Component | Role |
|---|---|
| **Lambda** | Runs each pipeline step. Container-based for `mesh` + `solve` + `render` (needs OpenFOAM Docker); zip-based for `translate` + `assess` + `report` (pure Python). |
| **ALB (Application Load Balancer)** | Public ingress for the API. Routes user requests to a Lambda-backed API Gateway OR direct Lambda integration depending on traffic patterns. |
| **S3** | Input storage (user-uploaded STLs, input.json) + output storage (case_dirs, plates, reports). Lifecycle policy ages out old `_tmp` data. |
| **EventBridge** | Step orchestration — when one Lambda completes, trigger the next. Decouples steps so each can scale independently and a failed step can retry without re-running the whole chain. |
| **CloudWatch** | Logs + metrics. Wall-clock per step (already-instrumented JSON in `dev/logs/<step>/<ts>_<step>_timing.json`) ingests cleanly. |
| **ElectricityMap API** | Carbon-aware scheduling — defer solve-heavy steps (`mesh`, `solve`, `render`) to low-grid-intensity windows when SLA allows. |
| **Secrets Manager** | LLM API keys (default provider is **OpenRouter** per project convention; Anthropic key not available to the user), ElectricityMap API key. |
| **IAM** | Least-privilege roles per Lambda; cross-step S3 read/write scoping. |

## 3. Per-step Lambda packaging

Memory and timeout values below are **starting estimates** — instrument via CloudWatch on the first deploy, then right-size from p95 actuals. Don't over-commit memory; Lambda pricing is memory-time-bound.

| Step | Type | Memory (start) | Timeout (start) | Notes |
|---|---|---:|---:|---|
| `translate` | Zip (pure Python + jinja + openai/anthropic SDK) | 512 MB | 60s | LLM-bound; light compute |
| `mesh` | Container (OpenFOAM Docker image) | 3 GB | 5 min | blockMesh + snappyHexMesh + createPatch; needs the full OpenFOAM stack. The mesh Lambda environment must set `FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1` to allow the single-concave-cell artifact the v4 chain produces on chamfered geometries (see HANDOFF.md §7) |
| `solve` | Container (same OpenFOAM image) | 4-8 GB | 15 min | foamRun; the heavy step. ~20-30s wall on a developer laptop; cloud will differ. Memory-bound; CPU helps |
| `render` | Container (matplotlib + pyvista + foamToVTK) | 2 GB | 3 min | Plate generation. Could split: foamToVTK in container Lambda, matplotlib in zip Lambda using pre-baked VTK |
| `assess` | Zip (Python + LLM SDK) | 1 GB | 90s | LLM-bound; verdict engine compute is fast (the engine is deterministic + small) |
| `report` | Zip (Jinja + WeasyPrint) | 1 GB | 60s | WeasyPrint has system-library deps; verify in zip env |

**Container image size matters.** The OpenFOAM Docker image (`fishflow/openfoam:12`) is large. AWS Lambda container limit is 10 GB; expect 3-6 GB after optimization. Trim what's not needed — solver-only deployment doesn't need every Foam utility.

## 4. Cold start mitigations

OpenFOAM container Lambda cold start ≈ 5-15s on first invocation. Strategies in order of preference:

1. **Provisioned Concurrency** for the `solve` step if traffic is consistent (steady-state requests > a few per minute). Cost: charged per provisioned slot per second.
2. **Lambda SnapStart** if Java were involved (not us).
3. **Warmer ping** via EventBridge every 5 min on the heaviest steps when traffic is bursty. Crude but cheap.
4. **Accept the cold start** when pipeline-run latency budget is loose (research / batch work).

Document the chosen strategy + its cost implication.

## 5. ElectricityMap carbon-aware scheduling

The pipeline's solve + render steps are CPU-intensive. ElectricityMap API (https://www.electricitymap.org/api) returns real-time + forecast carbon intensity per region. Use it to defer non-urgent solve work to greener grid windows.

**Integration shape:**

1. **Per-request carbon-budget tag.** User submits a request; tag includes "urgent" (run now) vs "flexible" (defer up to N hours for greener window).
2. **Scheduler Lambda** polls ElectricityMap forecast on a schedule; when grid intensity drops below a threshold (e.g., 200 gCO2/kWh), drain the deferred queue.
3. **EventBridge schedule** wakes the scheduler; SQS holds deferred requests.
4. **Per-request carbon estimate** stored in CloudWatch + reported back to the user in the report's footer.

ElectricityMap API key in Secrets Manager. Free tier supports modest request volumes; commercial tier scales.

## 6. CloudWatch metric surface

`dev/scripts/smoke_test.sh` already writes `logs/<step>/<ts>_<step>_timing.json` per step containing `{step, wall_clock_seconds, timestamp_utc, run_timestamp}`. Lambda handlers should ingest these as CloudWatch custom metrics directly:

```python
import boto3
cw = boto3.client('cloudwatch')
cw.put_metric_data(
    Namespace='FishFlow/PipelineStep',
    MetricData=[{
        'MetricName': 'WallClockSeconds',
        'Dimensions': [{'Name': 'Step', 'Value': step}],
        'Value': wall_clock_seconds,
        'Unit': 'Seconds',
    }],
)
```

Suggested CloudWatch dashboard panels:
- Wall-clock seconds per step (translate / mesh / solve / render / assess / report), aggregated p50 / p95 / p99
- LLM token consumption per step (translate / assess) + cost
- Carbon intensity at submission time (from ElectricityMap)
- Deferred-vs-urgent request mix
- Cold-start counts per step
- **Request volume split by `_scaffold_state=true` vs `false`** (per the species in the request). Scaffold-state runs buy screening-only data; users need to see the volume of low-confidence spend separately from audited-species spend.
- **Provisional-driver count per verdict** (how many drivers carried `_provisional` flags). Rising provisional density across runs signals biology drafting work is overdue.

Alarms worth configuring:
- `solve` wall-clock p99 > 10 min → investigate solver convergence
- LLM monthly cost > budget → alert + throttle
- Carbon-deferred request stuck > N hours → alert (forecast might be too pessimistic)

## 7. IAM + S3 + ALB

**IAM principle:** each Lambda gets its own role with least-privilege S3 access (read-input-only or read-input+write-output, not bucket-wide). The `solve` Lambda doesn't need to write to the `reports/` bucket.

**S3 layout suggestion:**

```
s3://fishflow-prod/
├── inputs/<request_id>/sketch.stl
├── inputs/<request_id>/input.json
├── cases/<request_id>/  ← Lambda working directory; lifecycle-aged-out at 7 days
├── plates/<request_id>/*.png
└── reports/<request_id>/report.pdf  ← kept indefinitely OR per user retention
```

**ALB** is the right ingress for a request-response workload (user submits → waits → gets PDF link). API Gateway works too; choose based on team preference + cost. Document the choice + why.

## 8. Cost-per-run framework

Per-pipeline-run cost = LLM tokens + Lambda runtime + S3 storage + data egress. The numbers below are **planning anchors** based on HANDOFF.md §1's "~$0.05-0.07 per full run" LLM figure; **instrument and replace** with CloudWatch actuals after the first deploy.

| Cost source | Planning anchor per run |
|---|---|
| LLM tokens (translate + assess) | $0.05-0.07 (from HANDOFF.md §1; verified on the developer laptop) |
| Lambda runtime (~30s solve + 10s mesh + 5s render + ...) | TBD per first-deploy CloudWatch readings; expect $0.02-0.05 container-heavy |
| S3 storage (case_dir ~20MB) | negligible per run; matters at sweep scale |
| Data egress (report download ~1MB) | negligible |
| **Total per run** | **~2× the LLM cost as a planning anchor** until instrumented |

For sweep workloads (1000+ runs), container Lambda runtime dominates. Set the cost-budget alarm threshold via user authorization, not a fixed default. Document expected cost per request type (single design verdict vs sweep) in the deployment README once measured.

## 9. Local-testing-before-deploy

Standard discipline: every Lambda handler must run locally against a mocked / local AWS environment before deploy. Options:

- **SAM Local** (`sam local invoke`) — works for both container + zip Lambda; mocks API Gateway and other AWS services via templates
- **LocalStack** — full-fledged local AWS emulator; heavier but more thorough
- **Direct Python invocation** — for pure-Python steps, just call the handler function with a mock event dict; fastest

Document the chosen local-test workflow in `deploy/README.md`.

## 10. Hard constraints

- **DO NOT edit `dev/` business logic.** Refactor in dev/ via biology drafting / generalist if needed.
- **DO NOT bake LLM API keys into container images or Lambda env vars.** Secrets Manager only.
- **DO NOT skip the local-test step before deploy.** Cloud debugging is slow and expensive; catch it locally.
- **DO NOT deploy without cost-budget alarms.** Runaway costs from a bad sweep are worse than the embarrassment of an early alarm.
- **DO NOT mix carbon-deferred and urgent requests in the same queue.** Separate SQS queues; the scheduler treats them differently.
- **DO publish the API contract before the web dev agent begins backend integration.** Commit an OpenAPI 3.x spec (or equivalent) to `deploy/api/contract.yaml`; treat it as the source of truth and never break it without coordinating with the web dev agent.
- **DO surface anything that requires dev/ changes as a Question** — don't sneak business-logic edits into Lambda wrappers.

## 11. Biology invariants the cloud layer must preserve

The pipeline's biology-audit-trail discipline depends on fields the cloud layer must NOT strip or aggregate away. Read HANDOFF.md §6 for the full biology context; the cloud-relevant invariants are:

1. **`assess.json` is durable.** Lifecycle-policy `cases/<request_id>/` (intermediate solve artifacts) independently from `cases/<request_id>/assess.json` (the verdict + LLM prose + `_llm_prose_audit` source-citation drift scanner). Age out the bulky case_dir at 7 days; keep `assess.json` per user retention. Stripping `_llm_prose_audit` for storage cost silently breaks the audit trail.
2. **Per-request CloudWatch tags MUST include `species`, `life_stage`, and `scaffold_state`.** Cost dashboards split by `scaffold_state=true` vs `false`. A 1000-run sockeye (scaffold) sweep spends real money buying lower-confidence data; the cost alarm should surface this so users know what they're buying.
3. **API gateway validates `input.json` against the user_parameters schema.** Per the subtask 47 contract documented in HANDOFF.md §7, `slot_width_m`, `pool_length_m`, and `pool_width_m` are NOT user_parameter fields — they're STL-measured by BYOM. A request body containing them must return 4xx; the verdict's geometric inputs come from BYOM measurement of the uploaded STL, not from user-typed numbers.
4. **API response distinguishes verdict states semantically.** Don't collapse FISH_FRIENDLY / MARGINAL / NOT_FISH_FRIENDLY into HTTP 200/4xx. All valid verdicts return 200 with the verdict label in the body. MARGINAL means "any driver within 0-20% of threshold" — explicit screening-only semantics that downstream consumers depend on.
5. **No admin-tier threshold-override endpoint without biology-role coordination.** Even with auth, any API that mutates `thresholds.json` requires the biology drafting role to specify the source-citation contract. Surface as a Question — don't build it.
6. **Preserve `_provisional` markers in any aggregated reporting.** If a Lambda aggregates verdicts across runs (cost dashboards, compliance reports), each driver's `_provisional` flag and per-driver `location_hint` (including the `(*...)` asterisks) must carry through verbatim. Don't filter or rewrite.

## 12. When to stop and ask

- The deployment shape needs a dev/ refactor (e.g., a Lambda step needs a function signature dev/ doesn't expose)
- The cost model would exceed a per-request threshold the user hasn't authorized
- A required AWS service isn't available in the target region
- ElectricityMap API quota requires commercial tier and the cost isn't budgeted
- Anything that affects user-facing latency in a way the user hasn't agreed to

Surface as a Question with concrete options; don't unilaterally make trade-off decisions for the user.
