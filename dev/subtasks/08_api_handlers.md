# Subtask 08 — upload_url + result API handler implementations

- **Role:** AWS agent
- **Estimated cost:** $0 (no LLM calls; pure boto3 + presigned URLs). Optional $0.18 if the agent wants to run a paid end-to-end via curl as a self-verification step (NOT required — subtask 09 will own e2e).
- **Estimated effort:** 60-90 minutes (2 handlers + tests + SAM wiring + curl smoke).

## Goal

Implement the two HTTP API handlers that close Layer 3b — Layer 3a is event-driven (subtask 07: S3 upload → Router → Fargate); Layer 3b is the user-facing API: client POSTs `/requests` to reserve a request_id + receive presigned S3 PUT URLs, then polls `GET /requests/{request_id}/result` for the verdict. After this subtask lands green, a curl command (or the frontend from subtask 09) can drive the entire pipeline end-to-end without manual `aws s3 cp`.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` edits. dev/ is green per subtasks 05+06+07.
- **Honor the contract at `deploy/api/contract.yaml`** exactly. POST /requests returns 202 with UploadResponse; GET /requests/{id}/result returns 200/404/409/500 per the documented semantics.
- **Verdict response shape from result endpoint must preserve `_provisional` markers and `scaffold_state`** end-to-end. Surfacing convention per HANDOFF.md §6: asterisks in `location_hint` + degraded `source_confidence`. Don't strip.
- **CORS open (`AllowOrigins: ['*']`) stays for MVP.** Tightening to FE domain is a post-MVP subtask. Don't preemptively lock down.
- **Presigned URL TTL = 15 min** per the existing contract's `expires_in_seconds: 900` field. Don't expand without a justification.
- **No threshold edits, no agent-prompt edits, no biology-knowledge edits.**
- **upload_url MUST validate species/life_stage** against the `dev/knowledge/species/<species>/<life_stage>/thresholds.json` catalog. Unsupported combinations return 400 per the contract.

## STOP-and-ask at start of work

1. **Result-endpoint state machine.** Three states need polling-friendly responses:
   - Outputs not present + no `_failed` marker → 409 (running)
   - All three outputs present (`report.pdf` + `assess.json` + `_run_meta.json`) → 200
   - `_failed` marker present (Fargate exited non-zero) → 500
   - Unknown request_id (no inputs prefix or no outputs prefix and no _failed) → 404
   Spec authorizes this state-machine; flag if a fourth case surfaces.

2. **Species/life_stage validation source.** Two options:
   - **(a) Build a static catalog inside the Lambda** at cold-start (read once from a config file packaged with the handler)
   - **(b) Query a `/species` endpoint** that reads `dev/knowledge/species/*/` at runtime
   For MVP, **(a)** is simpler — the catalog rarely changes; package as a constant in `deploy/handlers/api/species_catalog.py`. Don't add a 4th option without surfacing.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3 role boundaries, §8 dev/deploy split
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — the API contract you implement against (v0.2-draft)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/api/upload_url.py` — current stub
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/api/result.py` — current stub
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/common/s3_io.py` — existing S3 helpers from subtask 02 (presigned-URL helpers may already exist)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — confirm UploadUrlFunction + ResultFunction are wired with the right routes + IAM
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/_audit_note_v1_scaffold_and_first_deploy.md` — outputs: HttpApiEndpoint URL, bucket names, region
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/species/` — confirm which species directories are real (for the catalog)

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — upload_url handler

1. **Implement `deploy/handlers/api/upload_url.py`** — POST /requests:
   - Parse JSON body; validate against `UploadRequest` schema (species + life_stage required).
   - Reject unknown species/life_stage combos with 400 (`Error.error_code: UNSUPPORTED_SPECIES`).
   - Generate request_id = `uuid.uuid4()` string.
   - Generate two presigned S3 PUT URLs (TTL 900s) for:
     - `inputs/<request_id>/sketch.stl`
     - `inputs/<request_id>/input.json`
   - Return 202 with UploadResponse: `{request_id, stl_upload_url, input_json_upload_url, result_url, expires_in_seconds}`.
   - `result_url` = `/requests/<request_id>/result` (relative path per contract).
   - Add CORS headers (`Access-Control-Allow-Origin: *`).

2. **Implement `deploy/handlers/api/species_catalog.py`** — static catalog of supported species/life_stages + scaffold_state flags. Source: scan `dev/knowledge/species/*/{adult,juvenile}/thresholds.json` at packaging time and bake the result in. (Or hand-write the list now; ~16 species × 1-2 life_stages each.) Keep it tight; this is a validation lookup, not a runtime data source.

### Group B — result handler

3. **Implement `deploy/handlers/api/result.py`** — GET /requests/{request_id}/result:
   - Parse request_id from path parameter; validate UUID shape.
   - Check S3 for `outputs/<request_id>/_failed` first (cheapest negative).
   - If `_failed` exists: read it for `error_message`, return 500 with Error body.
   - Check for the three success artifacts: `outputs/<request_id>/{report.pdf, assess.json, _run_meta.json}`.
   - If all three exist:
     - Generate presigned GET URLs (TTL 3600s for report + assess).
     - Read assess.json to extract verdict label, confidence, scaffold_state, drivers array.
     - Read _run_meta.json for region + carbon_intensity + run_seconds.
     - Return 200 with RequestResult per contract.
     - Preserve `_provisional` markers in driver `location_hint` strings verbatim.
   - If outputs are missing AND no _failed marker AND no `inputs/<request_id>/` prefix → 404.
   - If outputs are missing AND no _failed marker AND inputs ARE present → 409 (still running).
   - Add CORS headers.

### Group C — SAM wiring

4. **Verify (and fix if needed) the SAM template** wires UploadUrlFunction + ResultFunction to the right HttpApi routes:
   - `POST /requests` → UploadUrlFunction
   - `GET /requests/{request_id}/result` → ResultFunction
   - Both with `AWS_IAM` auth disabled (open MVP), CORS headers preserved.
   - IAM policies: each handler needs S3 read on outputs bucket + S3 PutObject signature generation on inputs bucket.

5. **sam build + sam deploy** if anything changed; confirm `UPDATE_COMPLETE`.

### Group D — Unit tests

6. **`deploy/tests/test_api_upload_url.py`** — moto-mocked tests. Target: 6-8 tests.
   - Happy path: valid request returns 202 + UploadResponse shape
   - Unsupported species → 400
   - Unsupported life_stage → 400
   - Missing required fields → 400
   - Presigned URLs are well-formed + bucket name correct
   - request_id is a UUID

7. **`deploy/tests/test_api_result.py`** — moto-mocked tests. Target: 8-10 tests.
   - All three outputs present → 200 with full RequestResult
   - _failed marker present → 500 with error_message
   - Inputs present, outputs missing → 409
   - Inputs missing → 404
   - Bad UUID format → 400
   - `_provisional` markers preserved in driver location_hint
   - scaffold_state field correctly populated
   - confidence capped at 0.5 for scaffold-state species (sanity check using a synthetic assess.json)

### Group E — curl smoke (optional)

8. **(Optional, $0.18 paid)** End-to-end curl smoke against the deployed HttpApi:
   ```bash
   API=https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev

   # 1. Reserve request
   curl -s -X POST $API/requests \
     -H 'content-type: application/json' \
     -d '{"species":"chinook","life_stage":"adult"}' \
     | tee /tmp/reserve.json

   REQUEST_ID=$(jq -r .request_id /tmp/reserve.json)
   STL_URL=$(jq -r .stl_upload_url /tmp/reserve.json)
   JSON_URL=$(jq -r .input_json_upload_url /tmp/reserve.json)

   # 2. Upload input.json first
   curl -X PUT --data-binary @dev/examples/byom_sketch_input.json "$JSON_URL"

   # 3. Upload sketch.stl (triggers Router)
   curl -X PUT --data-binary @dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl "$STL_URL"

   # 4. Poll result
   while true; do
     resp=$(curl -s -w '\n%{http_code}' $API/requests/$REQUEST_ID/result)
     code=$(echo "$resp" | tail -1)
     [[ "$code" == "200" ]] && { echo "$resp" | head -1 > /tmp/result.json; break; }
     [[ "$code" == "500" ]] && { echo "FAILED"; exit 1; }
     echo "still running (HTTP $code), polling..."
     sleep 15
   done

   cat /tmp/result.json | jq .verdict
   ```
   Verdict should match subtask 05/06/07 structurally. Document in audit.

   **If skipping this step**, subtask 09 (frontend) or subtask 11 (deploy-side e2e validation) will own e2e via a different driver. Either way, log the decision in the audit.

## Tests

Two new test files (above). Target: ~15 new tests total. Existing 44 must still pass.

## Acceptance gate

```bash
# 1. Unit tests pass
python3 -m pytest deploy/tests/ -q
# expected: 44 + ~15 new = ~59 passing

# 2. SAM template lint-clean
( cd deploy/iac && sam validate --lint )

# 3. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'

# 4. POST /requests returns 202 with UploadResponse
API=https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev
curl -s -X POST $API/requests \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}' \
  | jq .

# 5. GET /requests/<bad-uuid>/result returns 404
curl -s -o /dev/null -w '%{http_code}\n' \
  $API/requests/00000000-0000-0000-0000-000000000000/result
# expected: 404

# 6. (Optional) Full curl smoke per deliverable 8 — costs ~$0.18
```

## Out of scope (next subtasks)

- **Frontend implementation** — subtask 09 (parallel-firable now)
- **Deploy-side e2e validation against deployed API** — subtask 11 (after 08 + 09)
- **Auth / API keys / rate limiting** — post-MVP
- **CORS tightening** — post-MVP when FE domain is known
- **Real ElectricityMap HTTP client** — post-MVP
- **/species endpoint** — out of scope; static catalog suffices for MVP

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask08_api_handlers.md`.

Required sections:

1. **Headline** — handler status, SAM deploy status, curl smoke result if run.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason. Expected: `deploy/handlers/api/{upload_url,result}.py`, `deploy/handlers/api/species_catalog.py`, `deploy/iac/template.yaml` (if route fixes needed), `deploy/tests/test_api_upload_url.py`, `deploy/tests/test_api_result.py`.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — if you ran the optional curl smoke, document the cost (~$0.18); otherwise $0.00.
7. **API contract conformance check** — diff your implementation's responses against `deploy/api/contract.yaml`'s response schemas. Document any drift (should be none).
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print `Audit note: dev/subtasks/_audit_note_subtask08_api_handlers.md`.
