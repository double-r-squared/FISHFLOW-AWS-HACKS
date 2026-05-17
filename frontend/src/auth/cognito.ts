// Thin client for the Cognito Identity Provider REST API.
//
// We hand-roll fetch() against the documented `AWSCognitoIdentityProviderService`
// JSON-RPC interface rather than pulling in `amazon-cognito-identity-js` (~50KB
// gzipped) for the four calls we actually need: SignUp, ConfirmSignUp,
// ResendConfirmationCode, InitiateAuth (USER_PASSWORD_AUTH + REFRESH_TOKEN_AUTH).
//
// The endpoint is `https://cognito-idp.<region>.amazonaws.com/`. The HTTP method
// is always POST. The action is selected via the `X-Amz-Target` header. The
// body is action-specific JSON. Errors come back as 4xx with a JSON body of the
// shape `{ __type: "<ErrorType>", message: "..." }`.

import type { AuthSession, AuthUser } from './types'

const REGION =
  (import.meta.env.VITE_COGNITO_REGION as string | undefined) ?? 'us-west-2'
const USER_POOL_ID =
  (import.meta.env.VITE_COGNITO_USER_POOL_ID as string | undefined) ?? ''
const CLIENT_ID =
  (import.meta.env.VITE_COGNITO_USER_POOL_CLIENT_ID as string | undefined) ?? ''

function endpoint(): string {
  return `https://cognito-idp.${REGION}.amazonaws.com/`
}

export function cognitoConfigured(): boolean {
  return !!USER_POOL_ID && !!CLIENT_ID
}

export class CognitoError extends Error {
  code: string

  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

async function call<T>(action: string, body: Record<string, unknown>): Promise<T> {
  const res = await fetch(endpoint(), {
    method: 'POST',
    headers: {
      'content-type': 'application/x-amz-json-1.1',
      'x-amz-target': `AWSCognitoIdentityProviderService.${action}`,
    },
    body: JSON.stringify(body),
  })
  const text = await res.text()
  const parsed: unknown = text ? JSON.parse(text) : {}
  if (!res.ok) {
    const obj = (parsed ?? {}) as { __type?: string; message?: string }
    const code = (obj.__type ?? 'CognitoError').split('#').pop() as string
    throw new CognitoError(code, obj.message ?? `HTTP ${res.status}`)
  }
  return parsed as T
}

// ── Public surface ────────────────────────────────────────────────────────

export async function signUp(email: string, password: string): Promise<void> {
  await call('SignUp', {
    ClientId: CLIENT_ID,
    Username: email,
    Password: password,
    UserAttributes: [{ Name: 'email', Value: email }],
  })
}

export async function confirmSignUp(
  email: string,
  code: string,
): Promise<void> {
  await call('ConfirmSignUp', {
    ClientId: CLIENT_ID,
    Username: email,
    ConfirmationCode: code,
  })
}

export async function resendConfirmationCode(email: string): Promise<void> {
  await call('ResendConfirmationCode', {
    ClientId: CLIENT_ID,
    Username: email,
  })
}

interface InitiateAuthResponse {
  AuthenticationResult?: {
    IdToken: string
    AccessToken: string
    RefreshToken?: string
    ExpiresIn: number // seconds
    TokenType: string
  }
  ChallengeName?: string
}

export async function passwordAuth(
  email: string,
  password: string,
): Promise<AuthSession> {
  const res = await call<InitiateAuthResponse>('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: CLIENT_ID,
    AuthParameters: { USERNAME: email, PASSWORD: password },
  })
  if (!res.AuthenticationResult) {
    // Cognito returned a challenge (MFA, NEW_PASSWORD_REQUIRED, etc.). We don't
    // surface challenges in the MVP. Treat as a hard auth failure.
    throw new CognitoError(
      'UnexpectedChallenge',
      `Authentication requires an unsupported challenge: ${res.ChallengeName ?? 'unknown'}`,
    )
  }
  return sessionFromAuthResult(res.AuthenticationResult)
}

// Refresh a session using the stored refresh token. Cognito does NOT return a
// new refresh token on this flow, so we carry the old one forward.
export async function refreshAuth(refreshToken: string): Promise<{
  idToken: string
  accessToken: string
  expiresAt: number
  user: AuthUser
}> {
  const res = await call<InitiateAuthResponse>('InitiateAuth', {
    AuthFlow: 'REFRESH_TOKEN_AUTH',
    ClientId: CLIENT_ID,
    AuthParameters: { REFRESH_TOKEN: refreshToken },
  })
  if (!res.AuthenticationResult) {
    throw new CognitoError(
      'RefreshFailed',
      'Refresh token flow returned no AuthenticationResult',
    )
  }
  const r = res.AuthenticationResult
  return {
    idToken: r.IdToken,
    accessToken: r.AccessToken,
    expiresAt: Date.now() + r.ExpiresIn * 1000,
    user: userFromIdToken(r.IdToken),
  }
}

// ── helpers ───────────────────────────────────────────────────────────────

function sessionFromAuthResult(r: {
  IdToken: string
  AccessToken: string
  RefreshToken?: string
  ExpiresIn: number
}): AuthSession {
  return {
    user: userFromIdToken(r.IdToken),
    idToken: r.IdToken,
    accessToken: r.AccessToken,
    refreshToken: r.RefreshToken ?? '',
    expiresAt: Date.now() + r.ExpiresIn * 1000,
  }
}

// Decode a JWT payload without verifying the signature. Safe here because we
// only use the values for display + scheduling. The authoritative trust check
// happens server-side at the API Gateway JWT authorizer.
export function decodeJwtPayload(token: string): Record<string, unknown> {
  const parts = token.split('.')
  if (parts.length !== 3) throw new Error('not a JWT')
  // base64url, padding-stripped. Pad back to a multiple of 4 before atob.
  const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
  const padded = b64 + '='.repeat((4 - (b64.length % 4)) % 4)
  const json = atob(padded)
  return JSON.parse(json) as Record<string, unknown>
}

function userFromIdToken(idToken: string): AuthUser {
  const claims = decodeJwtPayload(idToken)
  return {
    sub: String(claims.sub ?? ''),
    email: String(claims.email ?? ''),
  }
}
