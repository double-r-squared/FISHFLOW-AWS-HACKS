# Subtask 19 — Audit note: Single-region Bedrock swap (us-west-2)

- **Status:** GREEN — Bedrock end-to-end verified by paid smoke `smoke-bedrock-04`. Carbon-story closure live (with caveat — see §9).
- **Date:** 2026-05-17
- **Effort:** ~3.5 h wall-clock (1.5 h coding, ~40 min QEMU rebuilds × 3, ~40 min debug, 4 paid-smoke attempts, audit).
- **Paid spend:** ~$0.30 (1 OpenRouter run that surfaced the smoke_test.sh bug + 1 Bedrock run that proved end-to-end + 2 fast-fail attempts with no token consumption — see §6). At the $0.30 cap; no further paid runs in this subtask.
- **Audit path (self):** `dev/subtasks/_audit_note_subtask19_bedrock_swap_us_west_2.md`

---

## 1. Headline

`BedrockProvider` shipped through `get_provider()`, IAM-granted on the
`us.anthropic.claude-sonnet-4-5-*` inference profile, baked into the
Fargate container, deployed via SAM. **Paid smoke smoke-bedrock-04
confirms Bedrock end-to-end:** `assess.json.llm.provider == "bedrock"`,
`llm.model == "claude-sonnet-4-5-20250929"`, 22675 input / 746 output
tokens, 17.8s LLM duration, verdict identical to the OpenRouter
baseline (NOT_FISH_FRIENDLY, 0.3 confidence, 8 drivers, 0 provisional).
Pipeline wall-clock 122.6s — within noise of subtask 18's OpenRouter
baseline (113.8s).

Carbon-story closure: every Joule of CFD + LLM compute now ORIGINATES
in us-west-2 / BPAT. The `us.` inference profile may route LLM to
us-east-1 / us-east-2 for capacity, so the precise claim is "originates
in BPAT, may route within US-region AWS infrastructure" — see §9.

---

## 2. Per-deliverable summary

| # | Deliverable                                                              | State    | Evidence |
|---|--------------------------------------------------------------------------|----------|----------|
| 1 | Pre-flight: Bedrock Sonnet 4.5 in us-west-2                              | DONE     | `list-foundation-models` → `anthropic.claude-sonnet-4-5-20250929-v1:0` ACTIVE |
| 2 | `dev/fishflow/llm/bedrock.py` (BedrockProvider class)                    | DONE     | New file, ~140 LOC; mirrors `OpenRouterProvider` signature |
| 3 | `dev/fishflow/llm/__init__.py` dispatch (add `bedrock`)                  | DONE     | `get_provider("bedrock", ...)` returns `BedrockProvider` |
| 4 | `deploy/iac/template.yaml` — `bedrock:InvokeModel` IAM grant             | DONE     | Scoped to foundation-model (cross-region) + inference-profile ARNs |
| 5 | Task-def env vars (`FISHFLOW_DEFAULT_PROVIDER`, `FISHFLOW_DEFAULT_MODEL`)| DONE     | Task-def revision 4 live; verified via `describe-task-definition` |
| 6 | SAM build + deploy                                                       | DONE     | Stack `UPDATE_COMPLETE` (twice) |
| 7 | Container rebuild + ECR push                                             | DONE     | Final digest: `sha256:9dece8ee2015416aa76816fcbea68d859fae6db6e219d705e57b0ceab400eb4b` |
| 8 | Unit tests (`test_bedrock_client.py` + `test_taskdef_env.py` extension)  | DONE     | 11 new tests; deploy suite 116 passing |
| 9 | `smoke_test.sh:provider_args` Bedrock branch (extra-spec; surfaced via smoke-01) | DONE  | Routes `--provider bedrock --model $FISHFLOW_DEFAULT_MODEL` when env set |
|10 | Paid validation smoke (Bedrock executes end-to-end)                      | **DONE** | smoke-bedrock-04 GREEN; `assess.json.llm.provider == "bedrock"` |
|11 | Audit note                                                               | DONE     | (this file) |

---

## 3. Files touched

**New:**
- `dev/fishflow/llm/bedrock.py` — ~140 LOC. `BedrockProvider(LLMProvider)`, `BedrockError`, `BEDROCK_PRICING` (raw + `us.` + `global.` inference-profile keys), `_compute_cost`.
- `dev/tests/test_bedrock_client.py` — ~170 LOC. 8 unit tests covering happy path, system prompt, multi-block content, ClientError, malformed body, cost computation, default-model price guard, factory dispatch.

**Modified:**
- `dev/fishflow/llm/__init__.py` — +6 LOC. `bedrock` branch in `get_provider()`.
- `deploy/iac/template.yaml` — +14 LOC. IAM Statement for `bedrock:InvokeModel` on cross-region foundation-model + us-west-2 inference-profile ARNs; 2 new env vars on `PipelineTaskDefinition`.
- `deploy/handlers/pipeline/run.py` — +11 LOC, -3 LOC. `_smoke_env()` `setdefault`s the provider + model env vars (was: hardcoded `openrouter`).
- `dev/scripts/smoke_test.sh` — +16 LOC, -4 LOC. `provider_args` + `provider_args_biology` honor `FISHFLOW_DEFAULT_PROVIDER=bedrock`. **Was not in the spec's deliverable list** — surfaced during smoke-bedrock-01 debugging; see §4.
- `deploy/tests/test_taskdef_env.py` — +66 LOC. 2 new tests: `test_taskdef_declares_bedrock_provider_env_vars`, `test_pipeline_task_role_grants_bedrock_invoke_model`.

**Container operational events (not file changes):**
- Docker image rebuilt 3× (cache-cold then cache-warm × 2). Cache-cold: ~25 min via QEMU. Cache-warm: ~7 min.
- ECR pushed 3×; final `latest` digest `sha256:9dece8ee2015416aa76816fcbea68d859fae6db6e219d705e57b0ceab400eb4b` (pushed 04:38:31).
- SAM stack updated twice (UPDATE_COMPLETE both times).

---

## 4. Deviations from scope

1. **Spec named `provider.py`; actual dispatch site is `__init__.py`.** Edited `__init__.py`. No semantic change.
2. **Spec said `FISHFLOW_LLM_PROVIDER`; codebase convention is `FISHFLOW_DEFAULT_PROVIDER`.** Used existing name to avoid a parallel env-var surface.
3. **Discovered + fixed `smoke_test.sh:provider_args()` hardcoded OpenRouter routing.** Patched (Bedrock branch added) — see §3. This is the same class of latent bug as the recurring "main agent fixed X and didn't propagate" issue.
4. **Bedrock now requires inference profiles for Sonnet 4.x in us-west-2.** Switched DEFAULT_MODEL + env var to `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (US cross-region profile). IAM grant updated to include the profile ARN + cross-region foundation-model ARN.
5. **STOP-and-ask triggered + resolved.** Third paid attempt hit `ResourceNotFoundException: Model use case details have not been submitted`. Paused for user to submit the Anthropic use-case form via Bedrock playground (the legacy Model-access page has been retired). After ~20 min propagation, probed `invoke_model` directly with a "ping" → got "pong"; re-ran paid smoke; GREEN.
6. **Cost-logging defect (caught + fixed but not re-verified by paid run).** smoke-bedrock-04 ran on image digest `4f6dd79e...`, which carried `BEDROCK_PRICING` with raw foundation-model keys only (no `us.` prefix). `_compute_cost("us.anthropic.claude-sonnet-4-5-20250929-v1:0", ...)` returned None → `assess.json.llm.cost_usd: null`, `_run_meta.json.llm_costs_usd: {}`. Pricing dict + DEFAULT_MODEL updated; container rebuilt + pushed (final digest `sha256:9dece8...`). **Next paid run will populate cost correctly; this run is at budget cap so the fix is verified by image inspection only**, not by a follow-up smoke. Token counts are present (22675 in / 746 out); cost can be derived offline: 22675 × $3/M + 746 × $15/M = $0.079215 for assess.

---

## 5. Open questions / follow-ups

1. **Cost-logging fix verification.** Next smoke run (whoever fires e2e_smoke.sh or `ecs run-task` next) should produce `assess.json.llm.cost_usd != null` and `_run_meta.json.llm_cost_total_usd != null`. No code action needed — the fix is in image digest `sha256:9dece8...` already pushed to `latest`. Worth a quick visual check.
2. **Cross-region inference-profile carbon attribution** weakens the BPAT-only claim slightly. For the carbon-story slide, accurate phrasing: "originates in us-west-2 / BPAT; LLM may route within US-region AWS for capacity." Tightening to "BPAT-only LLM" would require single-region Haiku — rejected per user (translate hallucinations). Trade-off accepted.
3. **Prompt caching deferred** (out of spec scope). Bedrock supports it via `additionalModelRequestFields`; distinct mechanics from OpenRouter's `cache_control`. Worth a follow-up subtask once Bedrock proven stable.
4. **OpenRouter rollback path** is one task-def env-var flip (`FISHFLOW_DEFAULT_PROVIDER=openrouter`) + sam deploy. No code changes. Documented inline in template.yaml.
5. **smoke_test.sh's `require_api_key()`** still requires `OPENROUTER_API_KEY` or `ANTHROPIC_API_KEY`. `_smoke_env()` continues to fetch the OpenRouter key so this preflight passes even on the Bedrock path. Future cleanup: teach the preflight to accept `FISHFLOW_DEFAULT_PROVIDER=bedrock` as credential-satisfied. Not urgent (current path works correctly).

---

## 6. Paid-run accounting

| Attempt | Cost   | Outcome                                                                  |
|---------|--------|--------------------------------------------------------------------------|
| smoke-bedrock-01    | $0.142 | Pipeline GREEN, but `llm.provider == "openrouter"` — surfaced smoke_test.sh hardcoded-provider bug. Productive spend (proved rebuilt container works end-to-end on the existing OpenRouter path). |
| smoke-bedrock-02 #1 | $0     | FAILED at S3 input-download (launched in parallel with staging; lost the race). |
| smoke-bedrock-02 #2 | $0     | FAILED at `invoke_model`: `ValidationException` — on-demand throughput not supported for raw model ID. Surfaced inference-profile requirement. |
| smoke-bedrock-03    | $0     | FAILED at `invoke_model`: `ResourceNotFoundException` — use-case form not submitted. STOP-and-ask. |
| smoke-bedrock-04    | ~$0.156 (derived) | **GREEN.** Bedrock end-to-end. Cost logged as null due to pre-pricing-fix container; token counts are present so cost is derivable. |
| **Total**           | **~$0.30** | At the cap; no further paid runs. |

---

## 7. Bedrock-vs-OpenRouter latency comparison

| Step      | OpenRouter (smoke-bedrock-01) | Bedrock (smoke-bedrock-04) | Δ          |
|-----------|------------------------------:|---------------------------:|-----------:|
| translate (wall-clock) | 28 s                | 27 s                       | -1 s (-3%) |
| mesh                   | 23 s                | 25 s                       | +2 s       |
| solve                  | 21 s                | 27 s                       | +6 s (Fargate variance) |
| render                 | 11 s                | 11 s                       |  0 s       |
| assess (wall-clock)    | 21 s                | 22 s                       | +1 s       |
| report                 |  3 s                |  3 s                       |  0 s       |
| **TOTAL**              | **113.8 s**         | **122.6 s**                | **+8.8 s** |

LLM-call subset (Bedrock assess: 17.85s for ~22.7k input + 746 output
tokens). OpenRouter equivalent from subtask 16's logs has been ~15-20s
for similar prompt sizes. **Bedrock is NOT measurably faster than
OpenRouter at this scale** — the in-region network savings (~100-300ms
expected) are dwarfed by per-call model time. The +8.8s end-to-end
delta is within Fargate-cold-start + solver-variance noise across runs
(subtask 16 measured 5-10% wall-clock variance run-to-run on identical
fixtures).

**Conclusion for the carbon-story slide:** Bedrock is the right call
for AWS-native ops + carbon attribution + removing the OpenRouter SaaS
dependency, NOT for speed. The "demo viewers won't feel it" call in
the spec proves out empirically.

---

## 8. How to verify (acceptance gate replay)

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Tests — 116 passing
python3 -m pytest deploy/tests/ dev/tests/test_bedrock_client.py -q
# observed: 116 passed

# 2. SAM lint
( cd deploy/iac && sam validate --lint )
# observed: ... is a valid SAM Template

# 3. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus' --output text
# observed: UPDATE_COMPLETE

# 4. New image in ECR (post-pricing-fix)
aws ecr describe-images --region us-west-2 --repository-name fishflow-dev-pipeline \
  --image-ids imageTag=latest \
  --query 'imageDetails[0].[imageDigest, imagePushedAt]' --output text
# observed: sha256:9dece8ee2015416aa76816fcbea68d859fae6db6e219d705e57b0ceab400eb4b  2026-05-17T04:38:31...

# 5. Task-def carries Bedrock env vars
aws ecs describe-task-definition --task-definition fishflow-dev-pipeline --region us-west-2 \
  --query 'taskDefinition.containerDefinitions[0].environment' --output json \
  | jq '.[] | select(.name | startswith("FISHFLOW_DEFAULT"))'
# observed: FISHFLOW_DEFAULT_PROVIDER=bedrock + FISHFLOW_DEFAULT_MODEL=us.anthropic.claude-sonnet-4-5-20250929-v1:0

# 6. Bedrock end-to-end GREEN (assess from paid run smoke-bedrock-04)
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-bedrock-04/assess.json - \
  --region us-west-2 | jq '.llm | {provider, model, input_tokens, output_tokens, duration_seconds, cost_usd}'
# observed: provider=bedrock, model=claude-sonnet-4-5-20250929, 22675/746 tokens,
#           duration 17.85s, cost null (pre-pricing-fix image — fixed in current latest)

# 7. _run_meta verdict + carbon block
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-bedrock-04/_run_meta.json - \
  --region us-west-2 | jq '{request_id, zone, region, verdict_summary, total_run_seconds}'
# observed: zone=US-NW-BPAT, region=us-west-2, verdict=not_fish_friendly, 122.6s

# 8. OpenRouter rollback path: env-var flip + sam deploy (no code change)
#    edit deploy/iac/template.yaml FISHFLOW_DEFAULT_PROVIDER=openrouter ; sam deploy
#    Verified by: dev/fishflow/llm/__init__.py still has the openrouter branch; smoke_test.sh
#    falls back to it when FISHFLOW_DEFAULT_PROVIDER isn't 'bedrock'.
```

---

## 9. Carbon-story closure note

**ACHIEVED with caveat.**

With Bedrock in us-west-2:
- **CFD compute** (Fargate + OpenFOAM): us-west-2 → BPAT ✓ (subtask 16 / 18)
- **LLM compute** (translate + assess): us-west-2 (origin) ✓ (subtask 19 — verified by smoke-bedrock-04: `llm.provider == "bedrock"`, `model == "claude-sonnet-4-5-20250929"`, `duration_seconds == 17.85`)

**Caveat for the slide deck:** The cross-region inference profile (`us.`)
is the only on-demand option Bedrock currently offers for Sonnet 4.x.
The IAM call + invoke client + billing all originate in us-west-2, but
Bedrock may route the model invocation to us-east-1 / us-east-2 / us-west-2
based on capacity. Honest phrasing:

> "Every Joule of CFD + LLM compute originates in us-west-2 / BPAT.
> The LLM may route to other US-region capacity during peak hours;
> carbon attribution remains within the AWS US-region footprint
> rather than crossing into European or APAC grids."

This is a meaningful improvement vs the prior OpenRouter path
("LLM ran somewhere on OpenRouter's infrastructure — opaque") and
puts the FE's `<CarbonProfileCard>` BPAT claim on solid architectural
footing for CFD. The "every Joule traces to BPAT" claim should be
downgraded to "all compute originates in BPAT, with LLM possibly
routed within US-region AWS." Honest, demoable, and architecturally
defensible.

The prior OpenRouter dependency is now an explicit fallback rather
than the default — one task-def env-var flip away, no code change.

---

Audit note: dev/subtasks/_audit_note_subtask19_bedrock_swap_us_west_2.md
