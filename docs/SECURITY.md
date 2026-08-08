# Security model

## Implemented controls

- Argon2 password hashing.
- A single Firebase-compatible `__session` cookie that is signed, HttpOnly, SameSite=Lax and Secure in production.
- Server-tracked, revocable sessions for V3 logins, with direct-Cloud-Run migration support for the previous cookie name.
- Signed, session-bound CSRF tokens returned by `/api/session` and required in the `X-CSRF-Token` header; no second active CSRF cookie.
- Authentication burst limits and atomic durable identity/global operation quotas shared across instances.
- One-megabyte request limit by default.
- Security response headers and restrictive same-origin asset design.
- Generic production errors without provider bodies or secrets.
- OpenAI and SMTP secrets remain server-side in Secret Manager.
- The scheduler credential is stored in Secret Manager and passed only to the Cloud Run revision and Scheduler job.
- Per-object ownership checks and organization role checks.
- Hashed verification, reset, public-share and organization-invite tokens; public-share and invite lookup keys reveal no raw bearer value.
- HTTPS-only external content and intelligence links.
- Public Passport minimization and expiry/revocation; public consultant and intelligence payloads also omit internal account/author identifiers.
- Organization aggregate suppression below a configurable privacy threshold.
- Audit events for privileged and material lifecycle actions.
- Admin role derived only from the current configured email addresses; persisted role fields do not override configuration.
- Legacy V1/V2 stateless cookies stop authenticating after the first V3 password login, reset or password change.
- Portable account exports intentionally omit password hashes, token hashes, public-share hashes and session IP hashes.

## Threat boundaries

The service may receive automated traffic, credential attacks, malicious free text, oversized requests, cross-account access attempts, public-share guessing, quota abuse and attempts to place unsafe links or confidential information into records. V3 reduces these risks but does not make user-submitted professional data harmless.

## Deployment-owner responsibilities

Before a large or regulated launch, complete:

- independent penetration testing and dependency scanning;
- privacy policy, terms, consent and data-retention legal review;
- accessibility testing;
- custom-domain and email authentication configuration;
- backup, restore and disaster-recovery exercises;
- Cloud Armor or equivalent edge controls where appropriate;
- monitoring, alerting and incident response;
- data residency and regulated-data analysis;
- consultant identity/qualification verification procedures;
- content moderation and abuse reporting;
- policy for deletion of derived audit/backup records.

## Prohibited assumptions

- Automated lab passing is not independent verification.
- An administrator-approved consultant is only as trustworthy as the operator’s real verification process.
- A public Passport token is a bearer capability and must not be posted unintentionally.
- Firestore access rules are not the authorization boundary for this server application; application IAM and route checks are.
- AI output remains untrusted until profession-appropriate human verification.

## Version 3.0.4 account-link controls

- Signed CSRF and session tokens must use their canonical URL-safe Base64 representation before signature verification.
- Email verification and password-reset secrets are carried in the URL fragment, not the HTTP query string.
- Token hashes are stored at rest; raw bearer values are shown only to the recipient.
- Token consumption is an atomic storage operation in both SQLite and Firestore.
- Password reset invalidates all outstanding reset links for the account and revokes all server-tracked sessions.
- Password-reset requests return the same public response for existing and nonexistent accounts.
- SMTP errors are recorded as outbox metadata; production responses do not include debug URLs or provider details.
