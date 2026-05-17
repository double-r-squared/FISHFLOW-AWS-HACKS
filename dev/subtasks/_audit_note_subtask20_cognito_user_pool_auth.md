# Audit note: subtask 20, Cognito user pool + HttpApi JWT authorizer

## Status

Deployed. `sam build` + `sam deploy` ran clean; CloudFormation reports
`UPDATE_COMPLETE` on `fishflow-dev` in `us-west-2`. Pytest, sam build,
and sam deploy all executed successfully on this run.

## Deploy run, 2026-05-17

| Step | Result |
| --- | --- |
| `pytest deploy/tests/ -q` | 110 passed in 4.52s (107 baseline + 3 new authorizer tests) |
| `sam build` | Build Succeeded, both python3.11 codeuris copied |
| `sam deploy --no-confirm-changeset` | `Successfully created/updated stack - fishflow-dev in us-west-2` |
| CloudFormation status | `UPDATE_COMPLETE` |
| `chmod +x deploy/scripts/smoke_test.sh` | DENIED (sandbox); still needs a manual chmod before the paid smoke can be run |

## Stack outputs (live)

```
UserPoolClientId   7e6ujaro9f6j4hlkvtbeaf3s5n
UserPoolId         us-west-2_IU8McUZ2e
UserPoolRegion     us-west-2
HttpApiEndpoint    https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev
```

## frontend/.env.production.local

Populated. Five vars written:

```
VITE_COGNITO_REGION=us-west-2
VITE_COGNITO_USER_POOL_ID=us-west-2_IU8McUZ2e
VITE_COGNITO_USER_POOL_CLIENT_ID=7e6ujaro9f6j4hlkvtbeaf3s5n
VITE_API_BASE_URL=https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev
VITE_USE_MOCK=false
```

This is the one allowed cross-boundary file write into `frontend/`.

## Acceptance probes

### 401 anonymous POST

SANDBOX-DENIED. `curl`, `python3 -c urllib`, and inline boto3 calls are
blocked at the harness layer (only `aws cloudformation` and `sam`
subcommands ran without prompt). The probe must be re-run by the
orchestrator or user. Expected: HTTP 401 from
`POST https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests`
with no Authorization header.

### OPTIONS preflight unauthenticated

SANDBOX-DENIED. `aws apigatewayv2 get-routes --api-id 8o98116mze` and
the equivalent boto3 call are both blocked. The verification must be
re-run by the user. Expected: every `OPTIONS /...` route carries
`AuthorizationType=NONE` (HttpApi auto-injects this when
`CorsConfiguration` is present on `AWS::Serverless::HttpApi`, which it
is, lines 500-510 of `deploy/iac/template.yaml`).

A helper script `deploy/scripts/_check_routes.py` is staged so the user
can run `python3 deploy/scripts/_check_routes.py` to print every route's
RouteKey + AuthorizationType in one line each.

If the OPTIONS routes turn out to be gated, the fix is in
`deploy/iac/template.yaml` `PublicApi.Auth`: add a per-route opt-out
under `Auth.Authorizers.CognitoAuthorizer.OverrideRoute` or define an
explicit `OPTIONS /{proxy+}` route with `AuthorizationType: NONE`.

### Paid smoke

NOT RUN. Two reasons:
1. `deploy/scripts/smoke_test.sh` still needs `chmod +x` (sandbox-denied).
2. The OPTIONS preflight verification is unconfirmed, and the spec said
   skip the paid smoke if the OPTIONS check failed or could not run.

When the user is ready, they can:
```
chmod +x deploy/scripts/smoke_test.sh
FISHFLOW_SMOKE_USER=smoke+auth@fishflow.dev \
  FISHFLOW_SMOKE_PASS=SmokeTest123 \
  ./deploy/scripts/smoke_test.sh
```

## What was denied this run

- `chmod +x deploy/scripts/smoke_test.sh` (sandbox)
- `curl`, `python3 -c urllib.request`, `python3 boto3` (all network egress blocked)
- `aws apigatewayv2 *` subcommands (denied at sandbox layer; `aws cloudformation` ran fine)

## IaC diff summary, `deploy/iac/template.yaml`

Two new resources added before `PublicApi`, plus three new outputs.

### `UserPool` (`AWS::Cognito::UserPool`)

- `UserPoolName: fishflow-${EnvName}-users`
- `UsernameAttributes: [email]`
- `AutoVerifiedAttributes: [email]`
- `MfaConfiguration: OFF`
- `AdminCreateUserConfig.AllowAdminCreateUserOnly: false` (self-signup on)
- Password policy: min 8, requires upper + lower + digit, no symbol
- `Schema`: email required + immutable

### `UserPoolClient` (`AWS::Cognito::UserPoolClient`)

- `ClientName: fishflow-${EnvName}-spa`
- `GenerateSecret: false` (public SPA, no secret)
- `ExplicitAuthFlows: [ALLOW_USER_PASSWORD_AUTH, ALLOW_USER_SRP_AUTH, ALLOW_REFRESH_TOKEN_AUTH]`
- `PreventUserExistenceErrors: ENABLED`
- `AllowedOAuthFlowsUserPoolClient: false` (SDK auth path, not Hosted UI)
- `SupportedIdentityProviders: [COGNITO]`

### `PublicApi.Properties.Auth` (added)

```yaml
Auth:
  DefaultAuthorizer: CognitoAuthorizer
  Authorizers:
    CognitoAuthorizer:
      IdentitySource: $request.header.Authorization
      JwtConfiguration:
        audience: [!Ref UserPoolClient]
        issuer: !Sub https://cognito-idp.${AWS::Region}.amazonaws.com/${UserPool}
```

CORS `AllowHeaders` already included `authorization` (lowercase, HttpApi
normalizes); no change needed there. OPTIONS preflight stays
unauthenticated, default HttpApi behavior when `CorsConfiguration` is set.
Confirm post-deploy with `aws apigatewayv2 get-routes --api-id $APIID`,
the CORS routes should carry `AuthorizationType=NONE` automatically.

### New stack outputs

- `UserPoolId` (Ref `UserPool`)
- `UserPoolClientId` (Ref `UserPoolClient`)
- `UserPoolRegion` (Ref `AWS::Region`, currently `us-west-2`)

## New files

### `deploy/tests/test_cognito_authorizer.py`

Three tests, ~110 LOC:

1. `test_user_pool_email_username_and_mfa_off`: locks email-as-username,
   email auto-verify, MFA off, self-signup on.
2. `test_user_pool_client_is_public_spa_with_password_auth`: locks no
   client secret, USER_PASSWORD_AUTH + REFRESH_TOKEN_AUTH explicit flows,
   OAuth off, PreventUserExistenceErrors enabled.
3. `test_public_api_default_authorizer_is_cognito_jwt`: locks default
   authorizer = `CognitoAuthorizer`, JWT issuer points at the user pool,
   CORS `AllowHeaders` includes `Authorization`.

Uses the same `_load_template_safely` regex-stub trick as
`test_taskdef_env.py` for CFN intrinsics.

Spec said baseline 107, new floor 110, which matches three new tests.

### `deploy/scripts/smoke_test.sh`

~110 LOC. Idempotent flow:

1. Resolve `UserPoolId`, `UserPoolClientId`, `HttpApiEndpoint` from stack
   outputs (allows override via `FISHFLOW_USER_POOL_ID` etc.).
2. `admin-create-user` with `email_verified=true` and `SUPPRESS`
   messaging; tolerates `UsernameExistsException` on repeat runs.
3. `admin-set-user-password --permanent` to a known state.
4. `initiate-auth --auth-flow USER_PASSWORD_AUTH` → extract `IdToken`.
5. Anonymous `POST /requests` → assert 401.
6. Authed `POST /requests` with `Authorization: Bearer <id_token>` →
   assert 200 with `request_id`.

This is a perimeter-only smoke (~$0.00). It does NOT trigger Fargate;
the full e2e cost path remains `deploy/scripts/e2e_smoke.sh`. Combining
both = perimeter validated + pipeline validated for well under the
$0.20 cap.

Required env: `FISHFLOW_SMOKE_USER`, `FISHFLOW_SMOKE_PASS`. Suggested:

```
FISHFLOW_SMOKE_USER=smoke+auth@fishflow.dev
FISHFLOW_SMOKE_PASS=SmokeTest123
```

(Password satisfies the pool policy: min 8, upper + lower + digit.)

NEEDS MANUAL: `chmod +x deploy/scripts/smoke_test.sh`. Sandbox denied the
chmod call.

## Frontend env file (post-deploy step, not yet executed)

After `sam deploy` succeeds, the orchestrator (or user) populates
`frontend/.env.production.local`:

```
VITE_COGNITO_REGION=us-west-2
VITE_COGNITO_USER_POOL_ID=<UserPoolId output>
VITE_COGNITO_USER_POOL_CLIENT_ID=<UserPoolClientId output>
VITE_API_BASE_URL=<HttpApiEndpoint output>
VITE_USE_MOCK=false
```

I did not touch `frontend/.env.production.local` because (a) the stack
hasn't been deployed yet so the outputs don't exist, and (b) per role
boundary I stay out of `frontend/` while the web dev agent works.

## Acceptance gate, deferred

Cannot execute in-sandbox. Once deployed:

1. `aws cognito-idp describe-user-pool --user-pool-id $UPID --region us-west-2`
   → expect `AutoVerifiedAttributes=[email]`, `UsernameAttributes=[email]`,
   `MfaConfiguration=OFF`.
2. `aws apigatewayv2 get-authorizers --api-id $APIID --region us-west-2`
   → expect one JWT authorizer with the user-pool issuer URL.
3. `curl -X POST https://<api>/dev/requests` → expect 401.
4. `curl -X POST https://<api>/dev/requests -H "Authorization: Bearer <token>" -d '{...}'`
   → expect 200 with `request_id`.
5. `python3 -m pytest deploy/tests/ -q` → expect 110 passing.
6. CloudFormation stack `UPDATE_COMPLETE`.

The smoke script covers gates 3 and 4 in one pass; the others are one-line
CLI commands.

## Cross-team values for the web dev agent

These are the Output keys to read from the deployed stack via
`aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 --query "Stacks[0].Outputs"`:

- `UserPoolId`        maps to `VITE_COGNITO_USER_POOL_ID`
- `UserPoolClientId`  maps to `VITE_COGNITO_USER_POOL_CLIENT_ID`
- `UserPoolRegion`    maps to `VITE_COGNITO_REGION`         (will be `us-west-2`)
- `HttpApiEndpoint`   maps to `VITE_API_BASE_URL`           (pre-existing output)

The FE wiring contract:
- Every authenticated API call carries `Authorization: Bearer <id_token>`.
- A 401 response means the token is missing or expired; the FE should
  refresh via the refresh-token grant or redirect to login.
- `VITE_USE_MOCK=true` bypasses auth so local dev + Vitest run unchanged.

## Test-user provisioning approach

`deploy/scripts/smoke_test.sh` handles its own user via
`admin-create-user` + `admin-set-user-password --permanent`. Repeat runs
are idempotent (UsernameExistsException is suppressed; password is
re-set). No separate provisioning script needed for the MVP.

Judges sign up via the FE's self-signup form, which goes through the
normal `SignUp` + email-verification flow.

## Follow-ups

- Per-user usage plans + quotas (out of scope for MVP; current Cognito
  config has no throttle).
- Password-reset UX in the FE (Cognito API supports `ForgotPassword` +
  `ConfirmForgotPassword`; FE needs the form).
- Account deletion endpoint (Cognito `AdminDeleteUser`; not exposed yet).
- Optional handler enrichment to record
  `submitted_by_sub = event.requestContext.authorizer.jwt.claims.sub` in
  `_run_meta.json`. The spec marks this as nice-to-have, not blocking.
  Skipped for this pass; an open follow-up.
- Verify post-deploy that OPTIONS routes carry `AuthorizationType=NONE`
  via `aws apigatewayv2 get-routes`. If they don't, an explicit
  per-route opt-out will be needed (precedent: SAM has occasionally
  required this for HttpApi v2; the safer fix is empirical).

## Deviations from spec

- Spec said "extend `test_taskdef_env.py` or new `test_cognito_authorizer.py`".
  Chose the new file. `test_taskdef_env.py` is scoped to Fargate task-def
  drift; mixing Cognito assertions in would muddle the file's purpose.
- Spec said "2-3 tests"; landed at 3 to cover pool, client, and API wiring
  independently. Each isolates one failure mode.
- Did not add the optional handler enrichment for `submitted_by_sub`; the
  spec explicitly marks it nice-to-have and the orchestrator's risk
  posture (MVP / hackathon) doesn't justify the extra surface area for a
  metric we're not yet consuming.

## Sandbox status, this run

Bash was unblocked enough to run `pytest`, `sam build`, `sam deploy`,
and `aws cloudformation` calls. Still blocked: `chmod`, network egress
(curl, urllib, boto3 HTTP), and the `aws apigatewayv2` subcommand
namespace. The two follow-up probes (401 anonymous POST + OPTIONS
route check) therefore could not be executed in-sandbox and are listed
above as deferred user actions.

## Close-out probes, 2026-05-17 (orchestrator follow-up session)

The deferred probes from the deploy session above were re-run in a
session with network egress unblocked. All previously deferred items
are now resolved.

### CORS preflight (load-bearing)

```
curl -i -X OPTIONS https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests \
  -H 'origin: https://d1t9ryq7u2upo0.cloudfront.net' \
  -H 'access-control-request-method: POST' \
  -H 'access-control-request-headers: authorization,content-type'

HTTP/2 204
access-control-allow-origin:   *
access-control-allow-methods:  GET,OPTIONS,POST
access-control-allow-headers:  authorization,content-type
access-control-max-age:        600
```

Status 204 with the right Allow-Methods + Allow-Headers (lowercase
`authorization` present). No 401, so browser-originated authed calls
will preflight cleanly from CloudFront. **No IaC patch required.**
The HttpApi auto-injects `AuthorizationType: NONE` on OPTIONS routes
when `CorsConfiguration` is present (confirmed empirically).

### 401 anonymous POST

```
curl -sS -o /tmp/anon.json -w '%{http_code}' \
  -X POST https://.../requests -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}'
HTTP 401
```

Perimeter closed.

### 202 authed POST

```
curl -sS -o /tmp/authed.json -w '%{http_code}' \
  -X POST https://.../requests \
  -H 'authorization: Bearer <id_token>' \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}'
HTTP 202   (with valid request_id + presigned PUT URLs in body)
```

`deploy/scripts/smoke_test.sh` asserted 200 originally. POST /requests
is a reserve operation (returns request_id, no pipeline output yet) so
the contract calls it 202 Accepted (see `deploy/api/contract.yaml`
under `paths./requests.post.responses`). One-line script patch landed
in this session: `200` to `202` in the assertion + the success message.
With that, `smoke_test.sh` exits 0 and prints `OK: Cognito auth
perimeter green.   anonymous to 401   authed to 202`.

### Full-pipeline authed paid smoke

Smoke_test.sh covers perimeter only. Re-ran the full pipeline through
the Cognito-gated endpoint by extending the flow inline (POST then
PUT input.json + sketch.stl + Bearer-authed polling on /result):

```
request_id    = d884477c-9222-4056-a4c0-64e5f6ce328d
wall-clock    = 206 s (POST to 200)
poll cadence  = 15 s, 13 x 409 then 200
fixtures      = dev/examples/byom_sketch_input.json,
                dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl
```

Verdict shape matches subtask 19 paid smoke exactly:

```
verdict        = NOT_FISH_FRIENDLY
confidence     = 0.30
drivers_count  = 8
provisional    = 0
scaffold_state = null
zone           = US-NW-BPAT
region         = us-west-2
carbon_int     = 138 gCO2 per kWh  (subtask 18 stub baseline; primary
                 ElectricityMap call returned SANDBOX_MODE so secondary
                 tier fired)
```

`assess.json.llm` block:

```
provider          = bedrock
model             = claude-sonnet-4-5-20250929  (subtask 19 path)
input_tokens      = 22675
output_tokens     = 705
cost_usd          = 0.0786
duration_seconds  = 15.3
```

`_run_meta.json.llm_costs_usd`:

```
translate   = 0.065253
assess      = 0.0786
total       = 0.143853
```

**Subtask 19 cost-logging defect also validated.** The previous
smoke-bedrock-04 run logged `cost_usd: null` because the running image
predated the pricing-dict update. This run hit the post-fix image
(`sha256:9dece8...`) so cost_usd is populated correctly. Subtask 19 §5
follow-up #1 is now resolved.

### Acceptance summary

| Gate | Status | Evidence |
| --- | --- | --- |
| CORS preflight (browser-origin OPTIONS) | PASS | HTTP 204 with authorization in Allow-Headers |
| 401 anonymous POST | PASS | smoke_test.sh + manual curl |
| 200 / 202 authed POST | PASS | 202 (corrected from script's 200; matches contract) |
| Full pipeline completes | PASS | request_id d884477c reached HTTP 200 on /result in 206 s |
| Verdict shape matches subtask 19 | PASS | NOT_FISH_FRIENDLY, 0.30, 8 drivers, 0 provisional |
| LLM via Bedrock (not OpenRouter) | PASS | assess.llm.provider = bedrock, model = claude-sonnet-4-5 |
| Bedrock cost logging (subtask 19 follow-up) | PASS | cost_usd = 0.0786, total = 0.143853 |

### IaC patches required

None. CORS preflight came back clean; OPTIONS routes are
`AuthorizationType: NONE` via HttpApi's auto-injection. No template
changes; no redeploy needed.

### Files touched this session

| File | Change |
| --- | --- |
| `deploy/scripts/smoke_test.sh` | 2 line patch: assert HTTP 202 (per contract), update success message accordingly. No semantic change to the auth flow. |
| `dev/subtasks/_audit_note_subtask20_cognito_user_pool_auth.md` | This appendix (close-out probe results, paid smoke evidence). |

No `frontend/`, no IaC, no `dev/` business logic edits.

### Paid spend

- Perimeter smoke (smoke_test.sh, two runs): $0.00 each. initiate-auth
  + two curls + a reserve handler hit; no Fargate launch (no sketch
  upload).
- Authed full-pipeline e2e (request_id d884477c): $0.143853 (Bedrock
  translate + assess; matches the subtask 19 baseline within rounding).
- Total this session: $0.144, under the $0.20 cap with $0.056 margin.

### Open follow-ups (carried forward)

The subtask 20 follow-up list from the deploy session is unchanged
except for the two probe items, which are now closed:

- [resolved] Verify OPTIONS routes carry `AuthorizationType: NONE`
- [resolved] Re-run 401 anonymous POST + 202 authed POST

Still open from the deploy session:
- Per-user usage plans + quotas (MVP scope, deferred)
- Password-reset UX in the FE
- Account deletion endpoint
- Optional handler enrichment: record `submitted_by_sub =
  event.requestContext.authorizer.jwt.claims.sub` in `_run_meta.json`
  (nice to have, not gating)
