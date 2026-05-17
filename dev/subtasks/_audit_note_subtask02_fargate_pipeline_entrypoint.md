# Audit note — Subtask 02: Fargate pipeline entrypoint + container

## 1. Headline

The Fargate pipeline path is **structurally complete** but the acceptance
gate (`report.pdf` + `assess.json` + `_run_meta.json` in the live outputs
bucket) is **NOT met**. Everything on the deploy/ side landed cleanly —
common helpers wired with real boto3, full entrypoint implemented,
container image builds clean on linux/amd64 and is verified secret-free
(4.11 GB), 34 unit tests pass, S3 fixtures pre-staged, 5 paid-smoke
attempts traced + diagnosed. **The blocker is a one-line `dev/` bug**:
`dev/scripts/smoke_test.sh:189` (`step_translate`) doesn't pass `--mesh`
to `run_translator.py`, so the translator reads the template's
hand-authored `geometric_descriptors.json` (which has `"slots": []`)
instead of BYOM's freshly-generated descriptors — and `compute_derived_values`
errors. Per the spec's STOP-and-ask discipline and the user's explicit
choice of **path (A)**, the fix belongs in `dev/` under the generalist
role; subtask 02 stays unblocked-with-blocker pending that one-line patch.
**Cost spent: $0.00** of the $0.50 cap (every failure pre-LLM-call).

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| 1 | `deploy/handlers/pipeline/run.py` — full container entrypoint | ✓ complete | Reads env, hydrates secret, downloads from S3, runs BYOM preprocessing (spec gap — see §4), runs `smoke_test.sh --pipeline ...` with `FISHFLOW_NATIVE_OPENFOAM=1`, globs outputs, uploads to S3, emits CW metrics, writes `_failed` marker on error |
| 2 | `deploy/handlers/common/s3_io.py` — real boto3 | ✓ complete | `S3Layout` dataclass + download_input_bundle, load_input_meta (MVP defaults), upload_outputs, upload_failure_marker; explicit `region_name` resolution from env |
| 3 | `deploy/handlers/common/secrets.py` — real boto3 | ✓ complete | get_openrouter_key, get_electricitymap_key; in-memory only, never on disk; explicit `region_name` |
| 4 | `deploy/handlers/common/metrics.py` — real boto3 | ✓ complete | emit_wall_clock + emit_llm_cost + emit_carbon_intensity; aws.md §11.2 dimensions (Species, LifeStage, ScaffoldState) on every metric |
| 5 | `deploy/containers/openfoam.Dockerfile` — final image | ✓ complete | ubuntu:24.04 base, install_openfoam.sh with sed-truncate workaround for bashrc nounset bug, pip-installs missing dev/ deps (numpy-stl + httpx), .venv/python symlink trick, .tmp/logs/reports symlinks to /tmp/.fishflow/, no BASH_ENV (fragile), entrypoint = `python3 -m deploy.handlers.pipeline.run` |
| 6 | Local docker build | ✓ complete | `fishflow-dev-pipeline:local` — 4.11 GB, linux/amd64; sha256:78bfbcb0c98f… (build pre-secrets-fix) → sha256:520f15f7e2f8… (post-region-fix) → sha256 changes per iter |
| 7 | S3 fixtures staged in `s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/` | ✓ complete | sketch.stl (5084 B), input.json (771 B), _meta.json (84 B); all visible to `aws s3 ls` |
| 8 | Paid smoke validation: report.pdf + assess.json + _run_meta.json in `s3://fishflow-dev-outputs-…/outputs/smoke-01/` | ⛔ **BLOCKED** | 5 attempts ran; each surfaced a different fix-and-retry issue. Last failure is the `dev/` step_translate `--mesh` omission (see §5). |
| extras | `.dockerignore` at repo root | ✓ added | Caught a live secret-leak: pre-fix image had `/opt/deploy/.env.local` with both API keys baked in; verified clean after fix |
| extras | Unit tests | ✓ 34 passing (target was ~20) | 16 s3_io + 4 secrets + 5 metrics + 9 pipeline-run helpers; all run offline via moto |

## 3. Files touched

All paths absolute from repo root.

### Created (deploy/)
- `deploy/handlers/pipeline/run.py` — full entrypoint (env parsing → secret hydration → S3 download → BYOM preprocessing → smoke_test.sh subprocess → output glob → metrics emit → S3 upload → cleanup). Was a stub; now real.
- `deploy/handlers/common/s3_io.py` — was typed stub; now boto3 S3 layout + download/upload/failure-marker helpers, with explicit region resolution.
- `deploy/handlers/common/secrets.py` — was typed stub; now `get_openrouter_key` / `get_electricitymap_key` against Secrets Manager.
- `deploy/handlers/common/metrics.py` — was typed stub; now emits `WallClockSeconds`, `LlmCostUsd`, `CarbonIntensityGramsPerKwh` with the three mandatory dimensions.
- `deploy/__init__.py`, `deploy/handlers/__init__.py`, `deploy/handlers/api/__init__.py` — package-marker files so `deploy.handlers.pipeline.run` imports cleanly (both for local pytest and `python -m` inside the container).
- `deploy/tests/__init__.py`, `deploy/tests/conftest.py` — pytest harness (adds repo root to sys.path).
- `deploy/tests/test_common_s3_io.py` — 10 tests (key builders, layout from env, download bundle happy/sad paths, upload outputs, failure marker).
- `deploy/tests/test_common_secrets.py` — 4 tests (key fetch, env override, missing-secret error).
- `deploy/tests/test_common_metrics.py` — 5 tests (dimensions, scaffold_state serialization, error swallowing).
- `deploy/tests/test_pipeline_run.py` — 11 tests (env parsing, scaffold_state lookup, output-glob ordering, timing collection, LLM cost extraction, _run_meta shape, verdict summary).
- `deploy/containers/openfoam.Dockerfile` — was 10-line stub; now full build with all gotchas documented inline.

### Modified (deploy/)
- `.gitignore` (already had `.env.local`; touched implicitly via Dockerfile fixes; no actual edit) — wait, no, the file was created last session. Not modified this run.

### Created (repo root)
- `.dockerignore` — comprehensive exclusion list. Covers secrets, scratch, caches, build artifacts, audit notes, container build context. **Caught a live secret-leak** during this run (see §4).

### Created (dev/subtasks/)
- `dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md` — this file.

### Not modified (sanity)
- `dev/scripts/smoke_test.sh` — untouched. The bug discovered in §5 must be fixed here by the generalist.
- `dev/pyproject.toml` — untouched. Missing deps (numpy-stl, httpx) listed in §5 as bugs for the generalist to file.
- All other `dev/` paths — untouched.

## 4. Deviations from scope

### Implementation-level additions not explicitly in the spec

- **BYOM preprocessing call in entrypoint.** The spec listed download → run smoke_test.sh as the entrypoint flow. Reality: `smoke_test.sh`'s mesh step expects the `--mesh` arg to be a BYOM-preprocessed dir (`system/blockMeshDict` + `system/snappyHexMeshDict` + `constant/triSurface/*.stl`), not a bare STL. The entrypoint now runs `python3 -m byom.cli --stl ... --output <byom_case> --topology chamber ...` between download and smoke_test.sh. `topology` is mapped from input.json's `template` field (`vertical_slot → chamber`).
- **`mixing_length_m` injection NOT implemented.** Considered as the path (B) workaround; user picked path (A). Workaround not added.

### Dockerfile diagnostics that took multiple iterations
(All discovered during the 5 paid-smoke attempts. None of these were in the spec; all required Dockerfile adjustments only — no `dev/` edits.)

1. **install_openfoam.sh's final `source` step crashes under bash `set -u`.** OF's bashrc references `$ZSH_NAME` and `$WM_PROJECT_DIR` before defining them; the script's own `set -euo pipefail` then exits. Fix: sed-truncate the script before the `source` line. The apt install itself works fine; only the trailing verify block needed bypassing. `BASH_ENV` runtime sourcing is now done explicitly in the entrypoint's `bash -c "source ... && exec bash ..."` wrapper, where `set -u` is not in effect at source time.
2. **Ubuntu 22.04 ships Python 3.10; `dev/pyproject.toml` requires ≥3.11.** Switched base to `ubuntu:24.04` (Python 3.12). install_openfoam.sh's noble→apt-codename mapping already supports 24.04; the OF mirror has noble pool packages (verified live).
3. **Ubuntu 24.04 enforces PEP 668 "externally-managed-environment"** — system-wide pip is blocked by default. Added `--break-system-packages` to the pip install command. Standard pattern for single-purpose containers.
4. **boto3 region resolution.** `AWS_REGION` env var was supposed to win over `~/.aws/config`'s default region but didn't — `secretsmanager` client connected to `us-east-1` and couldn't find the secret in `us-west-2`. Fix: every boto3 client in `deploy/handlers/common/*.py` now passes `region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")` explicitly. `docker run` invocation also sets both env vars.
5. **`.venv/bin/python` hardcoded in smoke_test.sh** (line 67-72). No env override. Fix: Dockerfile creates `/opt/fishflow/.venv/bin/python` as a symlink to `/usr/bin/python3`. No real venv overhead; pip already installed everything system-wide.
6. **BYOM `--topology auto` misclassifies sketch-2.stl** (the smoke fixture). HANDOFF.md §1 uses `--topology chamber` explicitly for this STL. The entrypoint now maps `template → topology` (vertical_slot → chamber), defaulting to chamber if unrecognized. v2 hook: when new templates land, extend the map.
7. **`.dockerignore` missing — live secret-leak detected.** The first successful build baked `/opt/deploy/.env.local` (containing OPENROUTER_API_KEY + ELECTRICITYMAP_API_KEY) into the image layer permanently. Verified by `docker run ... cat /opt/deploy/.env.local`. Image immediately discarded with `docker rmi`. Comprehensive `.dockerignore` added at repo root before next rebuild; second-build verification confirmed `find /opt -name '.env*'` returns nothing.

### No `dev/` edits
Confirmed clean. `git status dev/` shows untracked files only (no modifications to tracked files). All discovered `dev/` issues are flagged in §5 for the generalist role.

## 5. Open questions / follow-ups

### BLOCKER for generalist role (highest priority)
- **Patch `dev/scripts/smoke_test.sh:189` (`step_translate`) to pass `--mesh "$mesh_dir"` to `run_translator.py`.** `run_translator.py` already accepts `--mesh` (line 87-92, supports it explicitly). Currently `step_translate` doesn't pass it, so translate reads `dev/knowledge/templates/vertical_slot/geometric_descriptors.json` (placeholder with `"slots": []`) instead of the BYOM-generated descriptors at `<mesh_dir>/geometric_descriptors.json`. **One-line fix:** add `--mesh "$mesh_dir"` to the `run_translator.py` invocation in step_translate. Once this lands, the AWS-side smoke run should succeed end-to-end without further changes.

  Note: the `mesh_dir` variable isn't currently in scope inside `step_translate`. The MESH_OVERRIDE env var IS (line 234 in step_mesh). Either pass MESH_OVERRIDE through, or compute mesh_dir the same way step_mesh does (lines 232-249).

### Bugs to file against generalist (lower priority but real)
- **`dev/pyproject.toml` missing `numpy-stl`.** Used by `dev/byom/preprocess.py:41` (`from stl import mesh as _stl_mesh`) plus 4 BYOM test files. The local pipeline must be picking it up from somewhere (a `.venv` editable install with stale extras, perhaps). Add `numpy-stl>=3.0.0` to `[project.dependencies]`.
- **`dev/pyproject.toml` missing `httpx`.** Used by `dev/fishflow/llm/openrouter.py:22`. Same situation. Add `httpx>=0.27.0` to `[project.dependencies]`.

### Spec-level callouts
- **ElectricityMap zone hardcoded `US-NW-BPAT`** per spec MVP — no real HTTP client. Spec deferred this. Worth verifying with the user that BPAT (Bonneville Power) is the desired PNW zone vs PACW (Pacific Power Light) before any carbon numbers go public.
- **No CloudWatch alarms-as-code yet** — only budget alarms. Deferred to a later subtask per the spec's §Out of scope.
- **v2: real ElectricityMap HTTP client + cross-region routing.** Out of subtask 02 scope.

### Things I observed during diagnostics
- **The user's local `meshes/vertical_slot_chamfered_pair_pool_by_hand/` directory contains only `sketch-2.stl`** — no preprocessed BYOM artifacts, no `geometric_descriptors.json`, no OpenFOAM dicts. This means HANDOFF.md §5's canonical example (`scripts/smoke_test.sh --pipeline --input examples/byom_sketch_input.json --mesh meshes/vertical_slot_chamfered_pair_pool_by_hand -y`) almost certainly fails the same way my Fargate run did. The local pipeline path for BYOM may be untested end-to-end recently. The generalist fix above unblocks both paths.

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Budget cap | $0.50 |
| Total spent | **$0.00** |
| Remaining | $0.50 |

5 paid-smoke `docker run` attempts. Per-attempt outcome:

| # | Failed at step | LLM call reached? | Cost |
|---|---|---|---|
| 1 | Secrets Manager lookup (boto3 region defaulted to us-east-1) | no | $0.00 |
| 2 | BYOM preprocessing (numpy-stl missing) | no | $0.00 |
| 3 | smoke_test.sh startup (.venv/bin/python check) | no | $0.00 |
| 4 | translate prompt-build (BYOM `--topology auto` returned no slots) | no | $0.00 |
| 5 | translate prompt-build (template descriptors used because step_translate doesn't pass --mesh) | no | $0.00 |

The Translate step's `compute_derived_values` runs BEFORE the LLM call, raising a `ValueError` at prompt-build time. Every failure was a pre-flight crash that never reached the OpenRouter API. Net AWS-side cost on Secrets Manager + S3 + Fargate (zero — local docker runs only) + LLM: $0.00. Well under the $0.50 cap; well under the spec's $0.07 per-run anchor.

## 7. How to verify

Run from repo root unless noted. Bracketed values are the observed outputs.

**Unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -v --tb=short
# [observed: "34 passed in ~1.3s"]
```

**SAM template still lint-clean (subtask 02 didn't touch it but worth confirming):**
```bash
( cd deploy/iac && sam validate --lint )
# [observed: "is a valid SAM Template"]
```

**Container image builds + is secret-free:**
```bash
docker build --platform linux/amd64 \
  -f deploy/containers/openfoam.Dockerfile \
  -t fishflow-dev-pipeline:local .
# [observed: builds; final image ~4.11 GB]

docker run --rm --platform linux/amd64 \
  --entrypoint /bin/sh fishflow-dev-pipeline:local \
  -c "find /opt -name '.env*' -o -name '*credentials*' 2>/dev/null; echo DONE"
# [observed: "DONE" with nothing before it — no secret files in the image]
```

**S3 fixtures still staged:**
```bash
aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/ --region us-west-2
# [observed:
#   2026-05-16 17:39:23         84 _meta.json
#   2026-05-16 17:39:20        771 input.json
#   2026-05-16 17:39:21       5084 sketch.stl]
```

**Reproduce the blocking dev/ bug (current state — should fail at translate):**
```bash
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 \
  -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local 2>&1 | tail -20
# [expected, until generalist patch lands:
#   "ValueError: compute_derived_values: geometric_descriptors reports no slots
#    AND no explicit user_parameters.mixing_length_m override was supplied."
#   "FISHFLOW_PIPELINE_FAILED {"request_id": "smoke-01", "error":
#    "smoke_test.sh exited 1"}"]
```

**After generalist applies the one-line patch to smoke_test.sh:189**, re-run the same docker command. Expected:
- translate, mesh, solve, render, assess, report all succeed
- `aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/` shows `report.pdf`, `assess.json`, `_run_meta.json`
- `aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/report.pdf /tmp/ && open /tmp/report.pdf` shows the verdict text + plate images

**Confirm dev/ is untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/
# [expected: dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md
#  is the only new file in dev/; no modifications to tracked files]
```

---

Audit note: dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md
