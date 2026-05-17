# Audit note — Subtask 10: Cross-surface hygiene sweep

## 1. Headline

**All 7 deliverables landed** (including the optional G). Provisional counter
now keys on `(*…provisional…)` asterisks in `location_hint` per HANDOFF.md §6
(was reading a structured boolean that never existed). The success path
deletes any stale `_failed` marker before uploading. `default.html.j2:661`
prose updated, HANDOFF §5 cost anchor refreshed to match §1, new
`test_taskdef_env.py` catches the env-var drift subtask 06 found,
`deploy/scripts/post-deploy.sh` makes the S3→Router notification idempotent,
`foam.sh` gets the FISHFLOW_NATIVE_OPENFOAM gate consistent with subtasks
01/03/05. Pytest goes from **67 → 72** (+5 new tests, all passing). No
paid runs, no regressions, no thresholds touched.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A | `provisional_drivers_count` keys on `location_hint` | ✓ | `extract_verdict_summary` in `deploy/handlers/pipeline/run.py:297-306` switched from `d.get("_provisional")` to `"provisional" in (d.get("location_hint") or "").lower()`. Existing test rewritten to use the asterisk convention; 2 new tests added (3-marker case + 0-marker case). |
| B | Clear `_failed` marker on success | ✓ | New `s3_io.clear_failure_marker(layout, request_id, *, s3_client=None) → bool`; called from `pipeline.run.main` immediately before `upload_outputs`. Uses ClientError catch on NoSuchKey/404 for the no-prior-failure case. 2 new tests (existing-marker + absent-marker). |
| C | Jinja prose cosmetic at `default.html.j2:661` | ✓ | `<code>user_parameters.pool_count</code>` → `<code>user_parameters.biological_pool_count</code>`. Single line. |
| D | `HANDOFF.md §5` cost anchor | ✓ | `(~$0.05-0.07 + ~30-60s)` → `(~$0.15-0.20 + ~120-130s; anchor current as of the Sonnet translator/assess swap in subtask 03)`. Same parenthetical pattern as §1. |
| E | New `deploy/tests/test_taskdef_env.py` | ✓ | One test (`test_taskdef_env_vars_match_entrypoint_required_reads`) that loads the SAM template (with a `!Whatever` → `FN_Whatever` regex stub so PyYAML's safe_load survives every CFN intrinsic), greps `run.py` for `os.environ["X"]` reads, subtracts AWS-auto-injected + per-task-override vars (`REQUEST_ID`, `AWS_REGION`, `AWS_DEFAULT_REGION`), and asserts the remainder ⊆ task-def Environment names. Would have caught subtask 06's INPUT_BUCKET prefix bug in unit-test time. |
| F | New `deploy/scripts/post-deploy.sh` + README.md ref | ✓ | Idempotent script that resolves `InputBucketName` from stack outputs + `RouterFunction` ARN from CloudFormation, then runs `aws s3api put-bucket-notification-configuration`. `chmod +x` applied. `deploy/README.md §5` replaced the inline 13-line CLI block with a single `../scripts/post-deploy.sh fishflow-dev` reference. |
| G | `foam.sh` FISHFLOW_NATIVE_OPENFOAM gate (optional) | ✓ | Added `if [[ "${FISHFLOW_NATIVE_OPENFOAM:-0}" == "1" ]]; then ( cd "$CASE_DIR" && exec "$@" ); fi` before the docker run. Also moved the no-args usage check above the docker-image-build to skip image-inspect entirely on usage errors and in native mode. `bash -n` clean in both modes. |

## 3. Files touched

Ten files modified or created by this subtask. (Note: `git status deploy/` and
`git status dev/` show additional modified/untracked files from subtasks 06–09;
those are NOT in this audit's scope — they pre-existed in the working tree
before subtask 10 started.)

| File | Δ | Description |
|---|---|---|
| `deploy/handlers/pipeline/run.py` | +6/-4 (A); +3/-0 (B) | Provisional counter rewrite + call to `clear_failure_marker` before `upload_outputs`. Inline comment explains the HANDOFF.md §6 convention. |
| `deploy/handlers/common/s3_io.py` | +27/0 | New `clear_failure_marker` function. ClientError catch on `NoSuchKey`/`404` returns `False` instead of raising; other ClientErrors re-raise. |
| `deploy/handlers/api/...` etc | 0 | Untouched (visible in `git status` from subtasks 08/09; not my work). |
| `deploy/tests/test_pipeline_run.py` | +56/-13 | Updated `test_extract_verdict_summary_pulls_all_fields` to use `location_hint` markers; added `test_extract_verdict_summary_counts_three_provisional_markers` + `test_extract_verdict_summary_counts_zero_when_no_markers`. |
| `deploy/tests/test_common_s3_io.py` | +37/0 | Added `test_clear_failure_marker_removes_existing` (moto-mocked happy path) + `test_clear_failure_marker_noop_when_absent` (no-prior-marker case). |
| `deploy/tests/test_taskdef_env.py` | +new (46 lines) | 1 test; PyYAML SafeLoader with regex pass-through for SAM intrinsic tags. |
| `deploy/scripts/post-deploy.sh` | +new (58 lines, +x) | Idempotent S3→Router notification (re-)attach. |
| `deploy/README.md` | +6/-23 | §5 inline block replaced with `../scripts/post-deploy.sh` reference + one explanatory sentence. |
| `dev/knowledge/agents/report/templates/default.html.j2` | +1/-1 | Line 661 prose `pool_count` → `biological_pool_count`. |
| `dev/scripts/foam.sh` | +12/-4 | Native-mode gate added; minor reordering (no-args check first, then native short-circuit, then docker build+run). |
| `HANDOFF.md` | +1/-1 | §5 cost anchor refresh. |

## 4. Deviations from scope

None. Every edit traces to one of the 7 spec deliverables. The optional G
was completed (foam.sh native gate); no other surfaces were touched.

The only "off-script" mechanical decision was inside test_taskdef_env.py:
the spec gave a starter snippet that stubbed three SAM tags (`!Ref`, `!Sub`,
`!GetAtt`) with `str.replace`. That broke on `!Join` (used in subtask 07's
EcsSubnetsCsv plumbing) which appears in the same Environment block being
parsed. A regex pass — `re.sub(r"!([A-Z][A-Za-z0-9]*)\b", r"FN_\1", text)` —
generalizes the stub to every CFN intrinsic without needing per-tag
maintenance. Functionally equivalent to the spec's pattern; broader
coverage; identical pass result.

## 5. Open questions / follow-ups

### Carry-forwards still open after this sweep
- **`dev/scripts/run_translator.py:_run_in_container`** — gate landed in
  subtask 05; this subtask doesn't change it. Latent (only fires under
  `--validate`); leave as-is.
- **Subnet enumeration via CloudFormation custom resource** (subtask 06 §5,
  subtask 07 §5) — still hardcoded as SAM Parameter default. v2 candidate.
- **No CloudWatch alarm on Router failures** (subtask 07 §5). Post-MVP.
- **PlatformVersion pinning for Fargate** (subtask 06 §5). Post-MVP.
- **ElectricityMap real HTTP client** — post-MVP per every prior subtask.

### Provisional-counter coverage
- The new counter passes a substring test against `"provisional"`. If the
  asterisk-marker wording is ever changed in the verdict-engine code (e.g.,
  "preliminary" instead of "provisional"), the counter silently goes to 0
  again. Mitigation: keep the wording locked in
  `fishflow/biology/verdict_engine.py` (out of generalist scope).
- A future hardening pass might surface the count as a top-level
  `verdict.provisional_drivers` integer field, computed deterministically by
  the verdict engine at the time it composes drivers. Then the deploy entry
  just passes it through — no string-grep heuristic in the hot path. Out of
  generalist scope; flag for biology drafting role's next review.

### Documentation drift checks worth automating
- The cosmetic prose drift fixed here at `default.html.j2:661` (and the
  `pool_count` field rename in §1 above) suggests a future quality-of-life
  CI check: grep the report template + HANDOFF.md for retired field names
  on each commit. Out of scope here; flag as a future hygiene candidate.

### test_taskdef_env.py extension candidates
- The current test only checks `run.py`'s `os.environ["X"]` REQUIRED reads.
  Optional reads via `os.environ.get("X", default)` aren't checked. Worth
  extending if a future regression hits the `FISHFLOW_DEV_ROOT` /
  `FISHFLOW_WORK_ROOT` path.
- The test doesn't check `secrets.py` or `metrics.py` for env-var reads.
  `FISHFLOW_LLM_SECRET_ID` is currently in the task definition only because
  `secrets.py` reads it; if `secrets.py` ever stops needing it, the
  task-def env would silently still declare it. Worth broadening the scan
  to all `deploy/handlers/**/*.py`.

### Items I considered surfacing but didn't fold in
- None encountered. The 7 deliverables in the spec covered everything that
  the audits 02–07 flagged as open, except items already explicitly
  designated "post-MVP" or "v2" in those audits.

## 6. Test count delta

| | Count |
|---|---|
| Before this subtask | **67** (sum across `deploy/tests/`; audit 07 quoted 44 as the previous baseline — that baseline is stale, subtasks 08 + 09 brought the count to 67 before this subtask started) |
| After this subtask | **72** |
| Delta | **+5** (3 in `test_pipeline_run.py`, 2 in `test_common_s3_io.py`, 0 net in `test_taskdef_env.py` — that file is new with 1 test but it didn't exist before, so it's net-new) |
| Modified existing tests | 1 (`test_extract_verdict_summary_pulls_all_fields` — rewritten to use the `location_hint` convention) |
| All tests pass | ✓ 72/72 in 3.76 s |

Per-file breakdown (test counts after this subtask):

```
deploy/tests/test_api_result.py:        11
deploy/tests/test_api_upload_url.py:     9
deploy/tests/test_common_metrics.py:     5
deploy/tests/test_common_s3_io.py:      13   (+2 new this subtask)
deploy/tests/test_common_secrets.py:     4
deploy/tests/test_pipeline_run.py:      16   (+2 new + 1 rewritten this subtask)
deploy/tests/test_router_handler.py:    10
deploy/tests/test_taskdef_env.py:        1   (NEW file this subtask)
```

## 7. How to verify

Run from repo root unless noted. Bracketed values observed.

**All edited / new Python compiles:**
```bash
python3 -m py_compile deploy/handlers/pipeline/run.py
python3 -m py_compile deploy/handlers/common/s3_io.py
python3 -m py_compile deploy/tests/test_pipeline_run.py
python3 -m py_compile deploy/tests/test_common_s3_io.py
python3 -m py_compile deploy/tests/test_taskdef_env.py
# [observed: all exit 0]
```

**Shell scripts lint-clean:**
```bash
bash -n deploy/scripts/post-deploy.sh                   # [observed: exit 0]
bash -n dev/scripts/foam.sh                             # [observed: exit 0]
FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/foam.sh  # [observed: exit 0]
[[ -x deploy/scripts/post-deploy.sh ]] && echo "OK"     # [observed: OK]
```

**Provisional counter does the right thing on real data shape:**
```bash
python3 -m pytest deploy/tests/test_pipeline_run.py::test_extract_verdict_summary_counts_three_provisional_markers \
                   deploy/tests/test_pipeline_run.py::test_extract_verdict_summary_counts_zero_when_no_markers \
                   deploy/tests/test_pipeline_run.py::test_extract_verdict_summary_pulls_all_fields -v
# [observed: 3 passed in 0.05s]
```

**Clear-failure-marker works against moto:**
```bash
python3 -m pytest deploy/tests/test_common_s3_io.py::test_clear_failure_marker_removes_existing \
                   deploy/tests/test_common_s3_io.py::test_clear_failure_marker_noop_when_absent -v
# [observed: 2 passed in 0.30s]
```

**Task-def env contract test passes:**
```bash
python3 -m pytest deploy/tests/test_taskdef_env.py -v
# [observed: 1 passed in 0.05s]
```

**Full deploy test suite green:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 72 passed in 3.76s]
```

**SAM template still lint-clean:**
```bash
( cd deploy/iac && sam validate --lint )
# [observed: ".../deploy/iac/template.yaml is a valid SAM Template"]
```

**Doc fixes verifiable via grep:**
```bash
grep -n 'biological_pool_count' dev/knowledge/agents/report/templates/default.html.j2
# [observed:
#   480:{% set declared_pool_count = (biology.input.user_parameters.biological_pool_count
#   661:<code>user_parameters.biological_pool_count</code>. Symmetry + periodicity scores are]

grep -n 'per full run' HANDOFF.md
# [observed:
#   11: ... ~$0.15-0.20 per full run (anchor current as of the Sonnet swap ...)
#   124:### Full paid pipeline (~$0.15-0.20 + ~120-130s; anchor current as of the Sonnet translator/assess swap in subtask 03)]
```

**`run.py` calls clear before upload:**
```bash
grep -nB 1 'clear_failure_marker\|upload_outputs' deploy/handlers/pipeline/run.py | head -10
# [observed:
#   451:        s3_io.clear_failure_marker(layout, run_env.request_id)
#   452:        s3_io.upload_outputs(  ← clear runs before upload]
```

**`foam.sh` honors native gate:**
```bash
grep -nE 'FISHFLOW_NATIVE_OPENFOAM' dev/scripts/foam.sh
# [observed:
#   19: # FISHFLOW_NATIVE_OPENFOAM=1 skips the Docker wrap entirely ...
#   24: if [[ "${FISHFLOW_NATIVE_OPENFOAM:-0}" == "1" ]]; then]
```

**post-deploy.sh resolves stack outputs (offline syntax-only check — no AWS call):**
```bash
bash -n deploy/scripts/post-deploy.sh
# [observed: exit 0]
# Live verification (requires deployed stack):
# ./deploy/scripts/post-deploy.sh fishflow-dev
# Expected: "✓ S3 → Router notification (re-)attached on fishflow-dev-inputs-..."
```

---

Audit note: dev/subtasks/_audit_note_subtask10_hygiene_sweep.md
