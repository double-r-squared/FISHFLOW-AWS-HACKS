# Subtask 19 — Single-region Bedrock swap (us-west-2)

- **Role:** AWS agent (cross-surface: `deploy/` IAM + container build + `dev/` LLM-client swap explicitly authorized)
- **Estimated cost:** $0.30 cap (one paid validation smoke ~$0.18; rest is container rebuild/push compute time which is local).
- **Estimated effort:** 2-3 hours wall-clock (~75 min coding, ~30 min QEMU rebuild, ~15 min push + smoke + audit).

## Goal

Replace OpenRouter with **AWS Bedrock in us-west-2** as the LLM provider
for both translate + assess. Single region (no multi-region routing —
that's a separate v2 subtask). Closes the carbon story end-to-end:
CFD compute already runs in us-west-2 / BPAT; with this subtask, the
LLM compute does too. Every Joule of the pipeline traces to one grid.

**This is a coherence + AWS-native-ops play, not a speed play.** Bedrock
in-region cuts ~100-300ms per LLM call vs the OpenRouter network hop —
total savings ~300ms on a ~120s pipeline (~0.25%). Demo viewers won't
feel it. The real wins are:
- **Carbon-story coherence** — LLM carbon attributes to BPAT, not "somewhere on OpenRouter's infrastructure"
- **AWS-native ops** — no third-party API key; native CloudWatch metrics for LLM calls (token counts, latency, errors)
- **No 5% OpenRouter markup** — saves ~$0.01/run (marginal)
- **Architectural cleanliness** — one less third-party SaaS surface

## Hard constraints (DO NOT VIOLATE)

- **Single region: us-west-2 ONLY.** No multi-region. The Fargate task
  always runs in us-west-2; Bedrock is called from us-west-2. If Bedrock
  in us-west-2 is unavailable for any reason (model retired, account
  access not approved), STOP — don't fall back to us-east-1 silently.
- **Paid budget cap $0.30.** One full validation smoke ~$0.18 (Sonnet
  via Bedrock; pricing identical to OpenRouter's Anthropic-base pass-
  through). Container rebuild is local CPU time, $0.
- **Preserve OpenRouter client** as a fallback / parallel implementation.
  Don't delete `dev/fishflow/llm/openrouter.py`. Provider selection is
  env-var driven (`FISHFLOW_LLM_PROVIDER=bedrock` (default new) or
  `openrouter`). Future: if Bedrock has an outage, flip back. Keeps
  options open.
- **Maintain the existing translator + biology prompt shapes.** The
  Bedrock client is a transport-layer swap; prompts don't change.
  Specifically the asterisk-marker `(*…provisional)` convention stays.
- **Preserve `_provisional` + `scaffold_state` flags** end-to-end —
  they flow through the deterministic verdict engine, which this
  subtask doesn't touch.
- **Preserve `value_check` invariants** — translator output must still
  pass canonical-derived-values verification.
- **DO NOT TOUCH `upload_url.py`'s ContentType-in-presigned-URL
  contract** — locked from past sessions.
- **DO NOT TOUCH `_meta.json` carbon-block shape** — subtask 18's
  three-tier fallback chain depends on it.
- **No threshold edits, no agent-prompt edits** (the Bedrock swap is a
  client-layer change; prompts in `dev/knowledge/agents/biology/*.md`
  stay untouched).
- **Re-apply the subtask-08 import-idiom** if new sibling modules are
  added in deploy/handlers/ — Lambda bundles are flat. (Bedrock client
  lives in dev/fishflow/llm/ which is the Fargate-container code, not
  Lambda — so this likely doesn't apply, but flag-during-implementation.)

## STOP-and-ask triggers

1. **Bedrock model access not approved on the AWS account.** Standard
   AWS accounts get Anthropic Claude family auto-approved or one-click
   approved in the Bedrock console; if the account hasn't ever invoked
   Bedrock, there's a 5-min approval flow. **Verify FIRST** before any
   coding via `aws bedrock list-foundation-models --region us-west-2`.
   If Claude Sonnet 4.5 (or the closest equivalent — `anthropic.claude-sonnet-4-5-20250929-v1:0`
   or `anthropic.claude-3-5-sonnet-20241022-v2:0`) isn't listed, STOP
   and surface — user may need to request access.
2. **Model ID divergence.** OpenRouter uses
   `anthropic/claude-sonnet-4.5`. Bedrock uses dotted-versioned IDs like
   `anthropic.claude-sonnet-4-5-20250929-v1:0`. The exact-matching ID
   on Bedrock for what the user is running today on OpenRouter — verify
   in the foundation-models list. If only an older Sonnet is available
   in us-west-2, surface; user may want to wait or accept the older
   model.
3. **Bedrock request/response shape differs from Anthropic-direct.**
   Bedrock's `bedrock-runtime.invoke_model` takes `body` as raw JSON
   bytes with the Anthropic Messages API shape inside. Same conceptually
   as OpenRouter's Anthropic-pass-through, but the wrapper differs.
   Surface if the existing prompt structure (system + messages array)
   doesn't translate cleanly.
4. **Token-counting differs.** Bedrock returns
   `usage: {input_tokens, output_tokens}` (snake_case in some responses,
   camelCase in others). Existing cost-accounting code in
   `dev/fishflow/llm/openrouter.py` parses OpenRouter's response shape.
   Surface if the Bedrock shape requires non-trivial accounting changes.
5. **Prompt caching.** OpenRouter supports `cache_control` blocks for
   prompt caching. Bedrock supports it differently (via
   `additionalModelRequestFields`). For MVP, **skip prompt caching** —
   our prompts are small enough this isn't the latency-driver.
   Surface if the existing code hard-relies on cache headers.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md` — cross-surface role primer for the dev/ side
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/fishflow/llm/openrouter.py` — existing client; mirror its public interface (you're providing a parallel implementation, not replacing it)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/fishflow/llm/provider.py` — provider-selection dispatch (env-var driven; you extend this)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/fishflow/agents/translator.py` — call site (don't edit prompt; just verify the new client is called correctly)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/fishflow/agents/biology.py` — second call site
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — `PipelineTaskRole` IAM (you add `bedrock:InvokeModel`)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/pipeline/run.py` — entrypoint reads env vars; verify `FISHFLOW_LLM_PROVIDER` propagation if env-var is not already set globally
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/containers/openfoam.Dockerfile` — for the rebuild step
- AWS Bedrock docs: https://docs.aws.amazon.com/bedrock/latest/userguide/model-ids.html (model IDs for region) + https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-anthropic-claude-messages.html (request/response shape)

Verify each. STOP on any miss.

## Concrete deliverables

### Group A — Bedrock client implementation

1. **Pre-flight: verify Bedrock model access** (~5 min, $0):
   ```bash
   aws bedrock list-foundation-models --region us-west-2 \
     --query 'modelSummaries[?providerName==`Anthropic` && contains(modelId, `sonnet`)].[modelId, modelLifecycle.status]' \
     --output table
   ```
   - Expected: at least one Sonnet model with `ACTIVE` status.
   - If empty / `LEGACY` only → STOP and surface; account access pending.
   - Pick the model ID closest to OpenRouter's `anthropic/claude-sonnet-4.5`. Likely `anthropic.claude-sonnet-4-5-20250929-v1:0` or similar; document the exact pick.

2. **Implement `dev/fishflow/llm/bedrock.py`** — same public interface
   as `openrouter.py`:
   - Class `BedrockClient(api_key: str = "", region: str = "us-west-2", model: str = ...)` (no api_key needed; IAM-based auth, but keep the param signature parallel to OpenRouter for clean swap)
   - `chat(messages: list[dict], system: str | None = None, max_tokens: int = ..., temperature: float = ...) → ChatResponse` — same return dataclass as openrouter.py (text, input_tokens, output_tokens, total_cost_usd)
   - Uses `boto3.client('bedrock-runtime', region_name=region).invoke_model(...)`
   - Request body: Anthropic Messages API shape (`{anthropic_version: "bedrock-2023-05-31", messages: [...], system: ..., max_tokens: ..., temperature: ...}`)
   - Response parses `body` JSON → returns `ChatResponse`
   - Cost computation: same pricing as direct Anthropic (Sonnet 4.5: $3/M input + $15/M output as of last check; pull current rates from a `BEDROCK_PRICING` dict at top of file)
   - Error handling: `ClientError` from boto3 → raise `LLMProviderError` (same exception type the rest of the code catches)

3. **Update `dev/fishflow/llm/provider.py`** dispatch:
   - Existing provider-selection logic likely uses `FISHFLOW_LLM_PROVIDER` env var
   - Add `bedrock` as a known value (alongside `openrouter` and `claude`)
   - Default to `bedrock` going forward (or keep `openrouter` default if the user prefers — flag this decision)

### Group B — IAM + container

4. **Update `deploy/iac/template.yaml`** — `PipelineTaskRole` policies:
   - Add a new policy block granting `bedrock:InvokeModel` on the
     specific model ARN(s) used. Tight ARN scoping (not `*`):
     ```yaml
     - Effect: Allow
       Action: bedrock:InvokeModel
       Resource:
         - !Sub arn:aws:bedrock:us-west-2::foundation-model/anthropic.claude-sonnet-4-5-*
     ```
   - Document inline that this is the LLM-provider IAM grant; if the
     model ID is updated in `bedrock.py`, the ARN here may need a
     parallel update.

5. **Update `Globals.Function.Environment.Variables`** OR the Fargate
   task definition's container env vars to set
   `FISHFLOW_LLM_PROVIDER=bedrock` so the entrypoint reads it on
   container startup. Lambda functions don't make LLM calls (they're
   API + Router), so the var doesn't strictly need to be on Lambdas —
   but adding it to Globals keeps env-var visibility consistent.

6. **`sam build && sam deploy`** to push the template change.

### Group C — Container rebuild

7. **Rebuild the Fargate container** with the new
   `dev/fishflow/llm/bedrock.py` + the env-var default:
   ```bash
   docker build --platform linux/amd64 \
     -f deploy/containers/openfoam.Dockerfile \
     -t fishflow-dev-pipeline:local \
     -t 226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest .
   ```
   - QEMU emulation on Apple Silicon → ~25 min wall-clock.
   - Sanity-check the built image has `bedrock.py`:
     ```bash
     docker run --rm --entrypoint /bin/sh fishflow-dev-pipeline:local \
       -c 'ls /opt/fishflow/dev/fishflow/llm/'
     # Expected: bedrock.py present alongside openrouter.py + provider.py
     ```

8. **ECR auth + push:**
   ```bash
   aws ecr get-login-password --region us-west-2 \
     | docker login --username AWS --password-stdin 226996537797.dkr.ecr.us-west-2.amazonaws.com
   docker push 226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest
   ```
   - Verify new digest in ECR (different from prior).

### Group D — Tests

9. **`dev/fishflow/llm/test_bedrock.py`** OR
   `dev/tests/test_bedrock_client.py` — unit tests with mocked boto3:
   - Happy path: invoke_model with messages → returns ChatResponse with text + token counts
   - System prompt path: system passed in → request body has `system` field
   - Error: ClientError raised by boto3 → `LLMProviderError` propagates
   - Cost computation: known token counts → expected $ cost
   - Target: 5-6 tests using `moto` or direct boto3-stubber

10. **`deploy/tests/test_taskdef_env.py` extension** — verify
    `FISHFLOW_LLM_PROVIDER` env var is declared in the task definition's
    Environment block (since the entrypoint reads it).

### Group E — Validation

11. **Pre-stage smoke fixtures at `inputs/smoke-bedrock-01/`** (new
    request_id to keep audit trail distinct):
    ```bash
    for f in sketch.stl input.json _meta.json; do
      aws s3 cp \
        s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/$f \
        s3://fishflow-dev-inputs-226996537797/inputs/smoke-bedrock-01/$f \
        --region us-west-2
    done
    ```

12. **Trigger one Fargate task via `aws ecs run-task`** (not via API
    upload path — simpler isolation for this validation):
    - Override REQUEST_ID=smoke-bedrock-01
    - Poll for STOPPED (~3-4 min)

13. **Verify the new code path executed:**
    - `aws ecs describe-tasks` confirms imageDigest is the new push
    - CloudWatch logs from the Fargate task should mention
      `provider=bedrock` and `model=anthropic.claude-sonnet-4-5-...`
    - `_run_meta.json.llm_costs_usd.translate` + `.assess` populated
      with new costs (likely within ±5% of OpenRouter for the same
      prompts/tokens)
    - `assess.json` carries the same verdict shape (NOT_FISH_FRIENDLY,
      8 drivers, 3 provisional-marked) — Bedrock prose may vary
      slightly from OpenRouter but the verdict engine is deterministic
      so PASS/FAIL is identical

14. **OpenRouter rollback check** (FREE — no paid run needed):
    - Verify flipping `FISHFLOW_LLM_PROVIDER=openrouter` (without
      redeploying anything else) would route back through the existing
      OpenRouter client. Unit-test or env-var dry-run; don't actually
      trigger a paid pipeline.

## Tests

Per Group D — 5-6 new unit tests + 1 extension. Total deploy + dev test
count should grow proportionally (current ~100; expect ~106 passing).

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Tests
python3 -m pytest dev/tests/ deploy/tests/ -q
# expected: prior count + 5-6 new tests; no regressions

# 2. SAM lint
( cd deploy/iac && sam validate --lint )

# 3. Stack UPDATE_COMPLETE (with new IAM)
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'

# 4. New image in ECR
aws ecr describe-images --region us-west-2 --repository-name fishflow-dev-pipeline \
  --image-ids imageTag=latest \
  --query 'imageDetails[0].[imageDigest, imagePushedAt]' --output text
# expected: digest differs from prior latest; pushedAt is recent

# 5. Paid smoke (Bedrock path)
# (see deliverable 12 — capture taskArn + assess.json from S3)

# 6. CloudWatch logs show Bedrock + new model ID
RID="smoke-bedrock-01"
aws logs filter-log-events --log-group-name /aws/ecs/fishflow-dev-pipeline \
  --region us-west-2 \
  --filter-pattern 'bedrock' --max-items 10 \
  --query 'events[*].[timestamp, message]' --output text
# expected: at least one line referencing provider=bedrock or model=anthropic.claude-sonnet-...

# 7. Verdict structurally matches subtasks 05/06/07/11/14/16/18
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-bedrock-01/assess.json /tmp/ --region us-west-2
jq '.verdict.verdict, .verdict.confidence, (.verdict.drivers | length)' /tmp/assess.json
# expected: "not_fish_friendly", 0.3, 8

# 8. OpenRouter rollback path still works (offline)
python3 -c "
import os
os.environ['FISHFLOW_LLM_PROVIDER'] = 'openrouter'
from dev.fishflow.llm.provider import get_client
c = get_client(api_key='dummy')
print('rollback client:', type(c).__name__)
"
# expected: OpenRouterClient
```

## Out of scope (next subtasks)

- **Multi-region Bedrock routing.** Pick-the-greenest-region-for-LLM. v2.
- **Bedrock prompt caching.** Different mechanics from OpenRouter's;
  defer until measured benefit.
- **Surfacing the provider in the report** (e.g., footer line:
  "Generated via AWS Bedrock · anthropic.claude-sonnet-4-5"). Could be
  a cosmetic doc polish; not in this subtask's scope.
- **Removing the OpenRouter dependency entirely.** Kept as fallback;
  removal is a separate decision after Bedrock proves stable in prod.
- **Bedrock model selection per-step.** Today: same model for translate
  + assess. Could split (cheaper Haiku for translate, Sonnet for
  assess) but the user has explicitly rejected Haiku for translate
  (hallucinations). Sonnet-on-both stays.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask19_bedrock_swap_us_west_2.md`.

Required sections:

1. **Headline** — Bedrock path live, model ID used, paid-smoke cost +
   per-call latency comparison vs OpenRouter baseline (subtask 16 had
   ~$0.141 / pipeline; this should be within ±5%).
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta. Expected: `dev/fishflow/llm/bedrock.py`
   (new), `dev/fishflow/llm/provider.py` (extended), `deploy/iac/template.yaml`
   (IAM + env var), `dev/tests/` (5-6 new tests), `deploy/tests/test_taskdef_env.py`
   (1 extension). Container rebuild + ECR push are operational events,
   not file changes.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named (esp. prompt
   caching, model-version pinning, multi-region future).
6. **Paid-run accounting** — actual $ spent vs $0.30 cap; cumulative
   session running total.
7. **Bedrock-vs-OpenRouter latency comparison** — per-call latency from
   CloudWatch logs (Bedrock) vs prior OpenRouter runs (subtask 16). Even
   if the diff is small (~100-300ms), document it for the carbon-story
   slide.
8. **How to verify** — acceptance-gate block with observed output.
9. **Carbon-story closure note** — confirm that with Bedrock in us-west-2,
   the entire pipeline (CFD + LLM) traces to BPAT. This is the line
   the slide deck can now say honestly.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask19_bedrock_swap_us_west_2.md`.
