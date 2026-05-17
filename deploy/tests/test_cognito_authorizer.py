"""Assert Cognito + HttpApi JWT-authorizer wiring in deploy/iac/template.yaml.

Subtask 20: gate POST /requests + GET /requests/{request_id}/result behind
a Cognito user pool. This test catches regressions on:

1. UserPool config (email-as-username, email verification, MFA off) — these
   are the values the FE assumes when it builds the sign-up form. Drift
   would silently break account creation.
2. UserPoolClient public-SPA shape (no client secret, USER_PASSWORD_AUTH +
   REFRESH_TOKEN_AUTH explicit flows). The smoke script's initiate-auth
   call needs USER_PASSWORD_AUTH; dropping it would fail paid e2e silently.
3. PublicApi default-authorizer wiring (DefaultAuthorizer: CognitoAuthorizer
   + JwtConfiguration.issuer points at the user pool). Without the default,
   every route would need explicit Auth blocks and we'd ship an open API
   the first time someone forgot one.

CFN intrinsics (!Ref / !Sub / !GetAtt / etc.) are regex-stubbed exactly
like test_taskdef_env.py does — same rationale, same approach.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")


def _load_template_safely(template_path: Path) -> dict:
    text = template_path.read_text()
    text = re.sub(r"!([A-Z][A-Za-z0-9]*)\b", r"FN_\1", text)
    return yaml.safe_load(text)


def _template() -> dict:
    repo_root = Path(__file__).parent.parent.parent
    return _load_template_safely(repo_root / "deploy" / "iac" / "template.yaml")


def test_user_pool_email_username_and_mfa_off() -> None:
    """Self-signup + email-as-username + email verification + MFA off.

    These four together define "demo-friendly" per the subtask 20 spec.
    Judges create accounts in-app via the FE; no admin involvement, no
    SMS factor that costs money / requires SNS setup."""
    pool = _template()["Resources"]["UserPool"]["Properties"]

    assert pool.get("UsernameAttributes") == ["email"], (
        "User pool must use email as the username attribute (subtask 20 spec). "
        f"Got {pool.get('UsernameAttributes')!r}"
    )
    assert pool.get("AutoVerifiedAttributes") == ["email"], (
        "User pool must auto-verify email (otherwise signup completes but "
        "the address is unconfirmed and login fails opaquely). "
        f"Got {pool.get('AutoVerifiedAttributes')!r}"
    )
    assert pool.get("MfaConfiguration") == "OFF", (
        "MFA must be OFF for the MVP. Enabling SMS-MFA incurs SNS cost and "
        f"breaks the no-symbol password policy assumption. Got {pool.get('MfaConfiguration')!r}"
    )
    admin_only = pool.get("AdminCreateUserConfig", {}).get("AllowAdminCreateUserOnly")
    assert admin_only is False, (
        "Self-signup must be ON (AllowAdminCreateUserOnly=false). Otherwise "
        "judges can't create their own demo accounts. "
        f"Got {admin_only!r}"
    )


def test_user_pool_client_is_public_spa_with_password_auth() -> None:
    """Public SPA client: no client secret, USER_PASSWORD_AUTH explicitly
    allowed (the smoke script depends on it), refresh-token flow on for
    long sessions, OAuth flows off (we use the SDK auth path, not hosted UI)."""
    client = _template()["Resources"]["UserPoolClient"]["Properties"]

    assert client.get("GenerateSecret") is False, (
        "Public SPA clients must NOT have a client secret (browsers can't "
        "safeguard one). GenerateSecret must be false. "
        f"Got {client.get('GenerateSecret')!r}"
    )
    flows = client.get("ExplicitAuthFlows", [])
    assert "ALLOW_USER_PASSWORD_AUTH" in flows, (
        "ExplicitAuthFlows must include ALLOW_USER_PASSWORD_AUTH — the smoke "
        "script's `aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH` "
        f"call requires it. Got {flows!r}"
    )
    assert "ALLOW_REFRESH_TOKEN_AUTH" in flows, (
        "ExplicitAuthFlows must include ALLOW_REFRESH_TOKEN_AUTH so the FE "
        f"can rotate id-tokens without a fresh login. Got {flows!r}"
    )
    assert client.get("AllowedOAuthFlowsUserPoolClient") is False, (
        "OAuth flows must be OFF; we use the SDK auth path, not Cognito "
        f"Hosted UI. Got {client.get('AllowedOAuthFlowsUserPoolClient')!r}"
    )
    assert client.get("PreventUserExistenceErrors") == "ENABLED", (
        "PreventUserExistenceErrors must be ENABLED to mask 'does this "
        f"email exist' enumeration. Got {client.get('PreventUserExistenceErrors')!r}"
    )


def test_public_api_default_authorizer_is_cognito_jwt() -> None:
    """HttpApi v2 default authorizer must be the Cognito JWT authorizer
    pointing at this stack's user pool. Default-on (not per-route) means
    we can't accidentally ship an unauthenticated POST /requests."""
    api = _template()["Resources"]["PublicApi"]["Properties"]
    auth = api.get("Auth", {})

    assert auth.get("DefaultAuthorizer") == "CognitoAuthorizer", (
        "PublicApi must declare DefaultAuthorizer: CognitoAuthorizer so every "
        "route is gated by default. Without it, each Event needs an explicit "
        f"Auth block and we'd ship an open API the first time one's forgotten. "
        f"Got {auth.get('DefaultAuthorizer')!r}"
    )
    authorizers = auth.get("Authorizers", {})
    cog = authorizers.get("CognitoAuthorizer", {})
    assert cog, "Authorizers.CognitoAuthorizer block missing from PublicApi.Auth"

    assert cog.get("IdentitySource") == "$request.header.Authorization", (
        f"IdentitySource must be the Authorization header (v2 syntax). "
        f"Got {cog.get('IdentitySource')!r}"
    )
    jwt_cfg = cog.get("JwtConfiguration", {})
    issuer = jwt_cfg.get("issuer")
    # After regex-stubbing, !Sub renders to a dict {"FN_Sub": "..."} OR
    # short-form `Fn::Sub: ...` parses to {"Fn::Sub": "..."} depending on
    # which YAML style the template uses. Handle both.
    if isinstance(issuer, dict):
        issuer = issuer.get("Fn::Sub") or issuer.get("FN_Sub") or ""
    assert isinstance(issuer, str) and "cognito-idp" in issuer and "UserPool" in issuer, (
        "JwtConfiguration.issuer must be the Cognito user-pool issuer URL "
        f"(https://cognito-idp.${{AWS::Region}}.amazonaws.com/${{UserPool}}). "
        f"Got {issuer!r}"
    )

    # CORS AllowHeaders must include Authorization so browsers can send
    # the bearer token. Case-insensitive check; HttpApi normalizes.
    cors = api.get("CorsConfiguration", {})
    allow_headers = [h.lower() for h in cors.get("AllowHeaders", [])]
    assert "authorization" in allow_headers, (
        "CorsConfiguration.AllowHeaders must include 'authorization' or the "
        f"browser will block the preflight. Got {cors.get('AllowHeaders')!r}"
    )
