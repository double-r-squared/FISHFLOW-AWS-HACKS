// Shape of an authenticated FishFlow user, derived from a Cognito ID token
// payload (JWT claims). Kept minimal: the FE only needs the email for the
// header chrome and the sub for any future "submitted_by" plumbing.

export interface AuthUser {
  sub: string
  email: string
}

// Session held in the AuthContext. Tokens live in memory only. No localStorage,
// no cookies. This means a hard refresh logs the user out, which is acceptable
// for the hackathon MVP and avoids XSS-stolen-token risk.
//
// expiresAt is the UTC epoch milliseconds at which the id_token's `exp` claim
// fires. AuthContext schedules a refresh ~5 minutes before this time using the
// refresh token.
export interface AuthSession {
  user: AuthUser
  idToken: string
  accessToken: string
  refreshToken: string
  expiresAt: number
}
