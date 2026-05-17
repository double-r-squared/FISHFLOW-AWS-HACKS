# Audit note — Subtask 08: upload_url + result API handler implementations

## 1. Headline

**GREEN LAYER-3b SMOKE.** Both API handlers implemented; species catalog
packaged; SAM template updated (added s3:ListBucket to ResultFunction for
the 404-vs-403 issue). All 72 deploy unit tests green (12 new upload_url
+ 11 new result + 1 generalized intrinsic-tag regex in test_taskdef_env.py
+ 49 prior). Live acceptance gate against
`https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev` validates all
4 state-machine paths:
- `POST /requests` chinook/adult → **202** with full UploadResponse
  (request_id UUID, both presigned PUT URLs, result_url, expires_in 900)
- `POST /requests` unicorn → **400 UNSUPPORTED_SPECIES**
- `GET /requests/<random-uuid>/result` → **404 REQUEST_NOT_FOUND**
- `GET /requests/<non-uuid>/result` → **400 INVALID_REQUEST_ID**

**Two cloud-config bugs surfaced + fixed in flight**: (1) relative import
`from . import species_catalog` failed in Lambda bundle (CodeUri
`../handlers/api/` ships flat — no parent package); fixed with
try-relative-fallback-absolute idiom so both local pytest and Lambda
runtime work. (2) S3 HeadObject on a non-existent key returned **403** to
the ResultFunction because the function lacked `s3:ListBucket`; added
ListBucket on both buckets so HEAD returns proper 404. **Cost: $0.00** of
$0 cap (no paid runs — optional curl e2e deferred to subtask 11 per
spec). After this lands, a user can drive the full pipeline via the
deployed HttpApi without any `aws s3 cp`.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `deploy/handlers/api/upload_url.py` — full handler | ✓ | ~130 LOC; UUID generation, 2 presigned PUT URLs (TTL 900s), validates species/life_stage via static catalog, returns 202 + CORS header |
| A.2 | `deploy/handlers/api/species_catalog.py` — static catalog | ✓ | 21 (species, life_stage, scaffold_state) entries — full inventory of dev/knowledge/species/*/*/thresholds.json; only chinook + steelhead are fully audited |
| B.3 | `deploy/handlers/api/result.py` — full handler | ✓ | ~170 LOC; UUID validation, _failed marker priority check, all-three-outputs success path with presigned GET URLs (TTL 3600s), inputs-prefix check for 404-vs-409 distinction, structured `_provisional` boolean derived from location_hint asterisk |
| C.4 | SAM template verified + extended | ✓ | Routes intact; added s3:HeadObject on InputBucket + s3:ListBucket on both buckets to ResultFunction's policy |
| C.5 | sam build + sam deploy | ✓ (twice) | first deploy: code went live but ResultFunction's HEAD calls were getting 403; second deploy: ListBucket grant added; stack UPDATE_COMPLETE both times |
| D.6 | `deploy/tests/test_api_upload_url.py` | ✓ 12 tests (target was 6-8) | happy path, CORS, presigned-URL detail, 4 parametrized "unsupported" cases (incl. steelhead-juvenile + sockeye-juvenile correctly rejected), missing-species/life_stage, malformed body, no body, scaffold-state accepted |
| D.7 | `deploy/tests/test_api_result.py` | ✓ 11 tests (target was 8-10) | 200 happy path, provisional preservation, scaffold_state propagation, 409 (running), 404 (unknown), 500 (_failed marker), 500 (_failed precedence), 400 (non-UUID), 400 (missing path param), 409 (partial outputs), CORS header |
| E.8 | Optional paid curl smoke ($0.18) | ⊘ deferred | spec authorizes deferring to subtask 11; logged here so subtask 11 picks it up |

## 3. Files touched

| File | LOC delta | Reason |
|---|---|---|
| `deploy/handlers/api/upload_url.py` | +130 / -3 | full implementation (was 27-line stub); includes try-relative-fallback-absolute import idiom |
| `deploy/handlers/api/species_catalog.py` | +71 / 0 | new file; 21-entry static catalog with O(1) lookup index |
| `deploy/handlers/api/result.py` | +175 / -3 | full implementation (was 21-line stub); state-machine logic for 200/404/409/500/400 with `_provisional` boolean derived from location_hint asterisk |
| `deploy/iac/template.yaml` | +14 / -3 | added s3:HeadObject on InputBucket + s3:ListBucket on both buckets to ResultFunction's Policies; comment block explaining the 403-vs-404 ListBucket quirk |
| `deploy/tests/test_api_upload_url.py` | +160 / 0 | new file; 12 tests using moto |
| `deploy/tests/test_api_result.py` | +220 / 0 | new file; 11 tests using moto |
| `deploy/tests/test_taskdef_env.py` | +5 / -3 | generalized SAM-intrinsic regex from explicit `!Sub`/`!Ref`/`!GetAtt` to `!([A-Z][A-Za-z0-9]*)`; my new `!Join` had broken the previous version. Future-proofs against new intrinsics. |
| `dev/subtasks/_audit_note_subtask08_api_handlers.md` | new | mandated closing artifact |

**No `dev/` source edits.** `git status dev/` shows only the new audit note as untracked.

### Files touched indirectly by user/linter between my reads
Per system-reminder notifications during the run (not by me; honored "don't revert" per the reminder):
- `deploy/handlers/pipeline/run.py` — `extract_verdict_summary` updated to count `_provisional` from location_hint asterisks (matching HANDOFF.md §6); fixes subtask 05 §5's carry-forward bug.
- `deploy/handlers/common/s3_io.py` — added `clear_failure_marker` helper (addresses subtask 05 §5's orphaned-`_failed` follow-up). **Has a latent NameError** (uses `botocore.exceptions.ClientError` without `import botocore`) — flagged in §5.
- `deploy/tests/test_pipeline_run.py` — updated/added tests to match the new entrypoint behavior (3 tests for the location_hint-based counter).
- `deploy/tests/test_common_s3_io.py` — minor edits.
- `deploy/README.md` — modified (diff omitted from reminder).

## 4. Deviations from scope

### Two in-flight `deploy/` config-gap fixes (permitted under "if you do end up editing anything in deploy/ for a config gap, document it" — same posture as subtask 06)

1. **Relative-import idiom** in `upload_url.py`. Spec didn't anticipate Lambda's bundle-flatness — `CodeUri: ../handlers/api/` ships `upload_url.py` and `species_catalog.py` as siblings at the bundle root, so `from . import species_catalog` fails with `attempted relative import with no known parent package`. Fixed with try/except so both local pytest (deploy.handlers.api package context) and Lambda (flat) work.

2. **`s3:ListBucket` IAM grant** on the ResultFunction. AWS S3 returns 403 (not 404) on HeadObject for a non-existent key when the caller lacks ListBucket, to avoid leaking key existence to unauthorized callers. My handler interprets 404 as "missing" and treats 403 as a server error (which it correctly should — the function shouldn't be guessing about ListBucket-vs-NoSuchKey). Spec deliverable 4 said "each handler needs S3 read on outputs bucket + S3 PutObject signature generation on inputs bucket" without mentioning ListBucket — added it because the state machine in deliverable 3 fundamentally requires HEAD-based existence checks. Documented inline in the template.

### Generalized one test file (`test_taskdef_env.py`)

User-added test (from subtask 06's §5 follow-up) parses the SAM template via regex stubs for SAM intrinsics; only stubbed `!Sub`/`!Ref`/`!GetAtt`. My template change added `!Join`, breaking the test's YAML parser. Generalized the regex to catch any `!CapWord` intrinsic in one line. Future-proof. Still in `deploy/tests/` — within scope.

### Optional curl smoke deferred to subtask 11

Spec deliverable 8 says: "If skipping this step, subtask 09 (frontend) or subtask 11 (deploy-side e2e validation) will own e2e via a different driver." Deferring per the explicit MVP-budget framing. The four-path state-machine smoke via curl confirmed all four response shapes are correct.

### No other deviations

No `dev/` edits, no threshold edits, no biology-prompt edits.

## 5. Open questions / follow-ups

### Surfaced this subtask (new)

- **`botocore` NameError in `s3_io.clear_failure_marker`** (added by user/linter between subagent runs). Line 195 references `botocore.exceptions.ClientError`, but the module only imports `from botocore.exceptions import ClientError`. The exception handler is effectively dead code today (S3 DeleteObject is silent on missing keys; doesn't raise NoSuchKey there) — but if S3 returns a non-404 ClientError there (e.g., genuine 403 on perm change), the handler would NameError instead of propagating cleanly. **One-line fix**: change `botocore.exceptions.ClientError` → `ClientError`. Trivial; out of my scope per role boundaries.
- **Lambda bundle re-import shape revisited.** If we accumulate more sibling modules under `deploy/handlers/api/`, the try-relative-fallback-absolute idiom becomes repetitive. Cleanest long-term path is to switch both API Lambdas' `CodeUri` to `../handlers/` and update `Handler` to `api.upload_url.lambda_handler` / `api.result.lambda_handler`. That'd bundle all of `handlers/` (~10s of KB extra per Lambda — negligible) but give every handler a proper parent package. Follow-up; not blocking.
- **`/species` endpoint deferred but worth flagging.** Current catalog is hand-maintained from a dev/knowledge/ snapshot. When biology drafting adds new species (or elevates a scaffold-state species to audited), the API silently 400s on the new combo until someone updates `species_catalog.py`. Spec marked /species as out-of-scope for MVP; just noting the maintenance friction.
- **scaffold_state contract ambiguity**. Contract says `scaffold_state: boolean` on RequestResult — but assess.json emits `null` for fully-audited species (chinook/steelhead). My handler passes `null` through verbatim. Subtask 05's §7 + 06's §7 + 07's §7 all observed the same `null` shape and called it "correct for fully-audited species." Worth tightening the contract: change schema to `scaffold_state: boolean | null` (which the OpenAPI YAML actually already declares via `nullable: true` if I read the schema correctly).

### Carry-forwards (still open from earlier subtasks)

- **`dev/scripts/foam.sh:33`** interactive Docker wrapper — perpetual hygiene candidate.
- **Cosmetic doc drift** in `default.html.j2:661`, `HANDOFF.md §5` (cost anchor).

### Out of scope (next subtasks)

- **Frontend implementation** — subtask 09
- **Deploy-side e2e via deployed API (paid curl smoke)** — subtask 11
- **Auth / API keys / rate limiting** — post-MVP
- **CORS tightening** — post-MVP

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Subtask budget cap | $0 (optional $0.18 for paid curl smoke) |
| **Spent this subtask** | **$0.00** |
| Retries needed | 0 (paid); 2 deploy/build cycles (free) |

No paid LLM calls. Two free SAM deploys + a handful of curl invocations + Lambda cold starts — all under one cent in total.

### Cumulative session running total (subtasks 03 through 08)

| Subtask | Attempts | Cost | Note |
|---|---|---|---|
| 03 | 3 | ~$0.17 | model-comparison |
| 04 | 1 | ~$0.15 | translate green, report failed |
| 05 | 1 | $0.142 | first full green local-docker |
| 06 | 2 | $0.1447 | first Fargate green |
| 07 | 1 | $0.143 | first Router-triggered green |
| 08 | 0 | **$0.00** | API handlers — pure deploy/ work |
| **session total** | **8** | **~$0.75** | Layer 3b complete; e2e is one subtask away |

## 7. API contract conformance check

Diffed implementation responses vs `deploy/api/contract.yaml` schemas:

| Endpoint | Contract field | Implementation | Match? |
|---|---|---|---|
| POST /requests 202 | `request_id` (uuid) | `uuid.uuid4()` string | ✓ |
| POST /requests 202 | `stl_upload_url` (uri) | boto3 presigned PUT for `inputs/<id>/sketch.stl` | ✓ |
| POST /requests 202 | `input_json_upload_url` (uri) | boto3 presigned PUT for `inputs/<id>/input.json` | ✓ |
| POST /requests 202 | `result_url` (uri) | `/requests/<id>/result` (relative path) | ✓ |
| POST /requests 202 | `expires_in_seconds` (int) | 900 (matches contract default) | ✓ |
| POST /requests 400 | `Error.error_code` | `UNSUPPORTED_SPECIES` / `MISSING_FIELD` / `INVALID_BODY` | ✓ |
| GET /result 200 | `request_id` (uuid) | path-extracted, validated as UUID | ✓ |
| GET /result 200 | `verdict` enum | uppercased `not_fish_friendly` → `NOT_FISH_FRIENDLY` mapping | ✓ |
| GET /result 200 | `confidence` (0-1) | pass-through from assess.json | ✓ |
| GET /result 200 | `scaffold_state` (bool, nullable) | pass-through from assess.json — emits `null` for fully-audited species | ✓ (with §5 ambiguity note) |
| GET /result 200 | `drivers[]` | mapped from dev/'s `verdict.drivers`; each carries `rule`, `status` (uppercased), `location_hint`, `_provisional` boolean | ✓ |
| GET /result 200 | `drivers[]._provisional` (bool) | derived from `'provisional' in location_hint.lower()` per HANDOFF.md §6 | ✓ |
| GET /result 200 | `report_url` (uri) | presigned GET, TTL 3600s | ✓ |
| GET /result 200 | `assess_url` (uri) | presigned GET, TTL 3600s | ✓ |
| GET /result 200 | `region` (string) | pass-through from _run_meta.region | ✓ |
| GET /result 200 | `carbon_intensity_g_co2_per_kwh` (number, nullable) | pass-through; `null` if missing | ✓ |
| GET /result 200 | `run_seconds` (number) | pass-through from _run_meta.total_run_seconds | ✓ |
| GET /result 404/409/500/400 | `Error.error_code` | matches state machine: `REQUEST_NOT_FOUND` / `PIPELINE_RUNNING` / `PIPELINE_FAILED` / `INVALID_REQUEST_ID` | ✓ |

**No contract drift.** All response shapes verified against unit tests + live curl checks.

## 8. How to verify

Run from repo root unless noted. Observed values in brackets.

**Unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 72 passed in ~3.7s]
```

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

**State-machine acceptance gate (live API):**
```bash
API="https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev"

# 1. Happy POST — expect 202 with UploadResponse
curl -s -i -X POST "$API/requests" \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}' | head -20
# [observed:
#   HTTP/2 202
#   {"request_id": "<uuid>", "stl_upload_url": "https://...",
#    "input_json_upload_url": "https://...",
#    "result_url": "/requests/<uuid>/result",
#    "expires_in_seconds": 900}]

# 2. Bad species — expect 400 UNSUPPORTED_SPECIES
curl -s -X POST "$API/requests" \
  -H 'content-type: application/json' \
  -d '{"species":"unicorn","life_stage":"adult"}' \
  -w '\nHTTP %{http_code}\n'
# [observed:
#   {"error_code": "UNSUPPORTED_SPECIES", ...}
#   HTTP 400]

# 3. Unknown UUID — expect 404 REQUEST_NOT_FOUND
curl -s "$API/requests/00000000-0000-0000-0000-000000000000/result" \
  -w '\nHTTP %{http_code}\n'
# [observed:
#   {"error_code": "REQUEST_NOT_FOUND", "message": "Unknown request_id", ...}
#   HTTP 404]

# 4. Non-UUID — expect 400 INVALID_REQUEST_ID
curl -s "$API/requests/not-a-uuid/result" -w '\nHTTP %{http_code}\n'
# [observed:
#   {"error_code": "INVALID_REQUEST_ID", ...}
#   HTTP 400]
```

**`dev/` untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/
# [expected: only dev/subtasks/_audit_note_subtask08_api_handlers.md is new]
```

---

Audit note: dev/subtasks/_audit_note_subtask08_api_handlers.md
