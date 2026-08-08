# WorkWise-X 3.0.4 — Public Deployment Audit

**Audit date:** 2026-08-03  
**Scope:** uploaded WorkWise-X application, account lifecycle, presentation publishing, Google Cloud deployment scripts, Firebase Hosting rewrite and GoDaddy custom-domain workflow.

## Overall assessment

The original package already contained a substantive password-reset implementation, but public recovery was not enabled by the primary deployment path and the site had no bundled presentation PDF. The audit also found a signed-token canonicalization defect that could allow a textually changed final Base64 character to decode to the same signed bytes. Version 3.0.4 corrects these issues while preserving the existing platform functionality and content.

## Corrections completed

### Account recovery

- SMTP configuration integrated into `deploy.sh`.
- SMTP password stored in Secret Manager and never included in browser assets.
- Generic password-reset request response prevents account discovery.
- Reset links are signed by random server tokens, hashed at rest, expiring and single-use.
- Token claiming is atomic in SQLite and Firestore.
- Reset links use URL fragments, which are not sent in the HTTP request line.
- A successful password change revokes all sessions and invalidates all other reset links.
- SMTP failure is recorded in outbox metadata without returning a different public response.

### Session and CSRF reliability

- Added canonical URL-safe token validation before CSRF and session signature verification.
- Retained Firebase-compatible `__session` authentication.
- Retained signed, session-bound CSRF headers without relying on a second cookie Firebase would strip.

### Public presentation and site consistency

- Added an eight-page marketing/platform PDF and editable PPTX source.
- Added visible presentation links on the main public experience.
- Standardized public branding as **WorkWise-X**, with **AI Advantage Navigator** as the product descriptor.
- Added Privacy Notice and Terms of Use views.
- Added a 1200×630 social preview, Open Graph/Twitter metadata, robots.txt sitemap reference and sitemap.xml.
- Updated metadata, canonical URL and social-preview text for `workwise-x.com`.

### Deployment reliability

- Removed hardcoded tenant project configuration.
- Added SMTP secret provisioning and Gmail defaults.
- Added version, readiness, presentation and reset-capability deployment checks.
- Updated Firebase Hosting and custom-domain helpers to accept the selected project.
- Retained the Toronto Cloud Run/Firestore default and Montréal Scheduler default.

## Items not independently verifiable from the package

- Actual Gmail acceptance and inbox delivery.
- Firebase custom-domain ownership and certificate status.
- Exact GoDaddy DNS records shown to the owner by Firebase.
- Production traffic, abuse patterns, billing ceilings and alerting.
- Legal sufficiency of the privacy notice and terms in every intended jurisdiction.
- Independent accessibility and penetration-test results.

These items require live owner-account testing or independent professional review before a broad launch.
