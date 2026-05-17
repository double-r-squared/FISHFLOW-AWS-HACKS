# Subtask 20: Cognito User Pool + API Gateway authorizer

## Objective

Gate the FishFlow API behind a Cognito User Pool. Anonymous requests on `POST /requests` and `GET /requests/{id}/result` return 401. Self-signup enabled, email verification required, demo-friendly (judges create accounts in-app). No per-user quotas yet.

## In scope

1. `AWS::Cognito::UserPool` in `deploy/iac/template.yaml`:
   - Username = email; self-signup on; email verification required; MFA off
   - Password policy: min 8 chars (upper, lower, digit); no symbol required
   - Token expiry defaults (id/access 1h, refresh 30d)
2. `AWS::Cognito::UserPoolClient`: public SPA flow, no client secret, OAuth flows OFF (SDK auth only), refresh tokens on.
3. **HttpApi v2 JWT authorizer** (stack uses `AWS::Serverless::HttpApi`, NOT REST v1). On `PublicApi.Properties.Auth`:
   - `Authorizers.CognitoAuthorizer.IdentitySource: $request.header.Authorization`
   - `JwtConfiguration.audience: [!Ref UserPoolClient]`
   - `JwtConfiguration.issuer: https://cognito-idp.${AWS::Region}.amazonaws.com/${UserPool}`
   - `DefaultAuthorizer: CognitoAuthorizer` (gates every method by default, covering `POST /requests` + `GET /requests/{request_id}/result`)
   - CORS `AllowHeaders` must include `Authorization`. OPTIONS preflight stays unauthenticated (default HttpApi behavior when `CorsConfiguration` is set; verify).
   - Claims arrive at `event.requestContext.authorizer.jwt.claims.sub` (note the `jwt.` segment vs REST v1's `.claims.sub`).
   - `ExplicitAuthFlows` on `UserPoolClient` must include `ALLOW_USER_PASSWORD_AUTH` + `ALLOW_REFRESH_TOKEN_AUTH` for the SDK-less FE + smoke-script path.
4. Stack outputs: `UserPoolId`, `UserPoolClientId`, `UserPoolRegion`.
5. Post-deploy: populate `frontend/.env.production.local` with:
   - `VITE_COGNITO_REGION=us-west-2`
   - `VITE_COGNITO_USER_POOL_ID=<stack output>`
   - `VITE_COGNITO_USER_POOL_CLIENT_ID=<stack output>`
6. Update `deploy/scripts/smoke_test.sh`: fetch `id_token` via `aws cognito-idp initiate-auth` (USER_PASSWORD_AUTH flow) against a test user. Test creds via env: `FISHFLOW_SMOKE_USER`, `FISHFLOW_SMOKE_PASS`. Pass token as `Authorization: Bearer ...` on subsequent curls.
7. Tests: add 2-3 covering authorizer wiring in `template.yaml` (extend `test_taskdef_env.py` or new `test_cognito_authorizer.py`). Existing 107 must pass (new floor 110).
8. SAM build + deploy + verify acceptance gate.
9. Optional: handler enrichment to record `submitted_by_sub` from `event.requestContext.authorizer.claims.sub` in `_run_meta.json` (nice to have, not blocking).

## Out of scope

Cognito hosted UI, MFA, social IDPs, per-user usage plans / quotas, custom email templates, pre-token-generation Lambda, password-reset flow customization, frontend work.

## Cross-team contract (web dev agent is building in parallel)

- Frontend env-vars listed above (will be populated by step 5)
- Every authenticated API call carries `Authorization: Bearer <id_token>`
- 401 = unauthenticated; the FE redirects to login on receipt
- `USE_MOCK` mode in the FE bypasses auth so local dev + Vitest work unchanged

## Acceptance gate

1. `aws cognito-idp describe-user-pool --user-pool-id $UPID --region us-west-2` returns the pool with `AutoVerifiedAttributes: [email]`, `UsernameAttributes: [email]`, `MfaConfiguration: OFF`
2. `aws apigatewayv2 get-authorizers --api-id $APIID --region us-west-2` shows a JWT authorizer with the user pool issuer
3. `curl -X POST https://<api>/dev/requests` (no Authorization) → 401
4. `curl -X POST https://<api>/dev/requests -H "Authorization: Bearer <valid_id_token>" -d '{...}'` → 200 with `request_id`
5. `python3 -m pytest deploy/tests/ -q` → all pass
6. CloudFormation stack `UPDATE_COMPLETE`
7. `frontend/.env.production.local` populated with the three values

## Paid spend cap

$0.20 single Cognito-authenticated e2e smoke. No retries beyond cap without user OK.

## Audit note

Write `dev/subtasks/_audit_note_subtask20_cognito_user_pool_auth.md` covering:
- IaC diff summary
- Acceptance evidence (curl outputs, stack outputs, describe-user-pool extract)
- Cross-team values (UserPoolId, ClientId, region) clearly listed so the web dev agent can verify
- Test-user provisioning approach (manual `admin-create-user`?  separate script?)
- Follow-ups: per-user quotas, password reset UX, account deletion
- Any deviations from this spec
