# WorkWise-X 3.0.4 — Public Email Recovery and Presentation Release

**Release date:** 2026-08-03  
**Public domain target:** `workwise-x.com`

## Purpose

Version 3.0.4 prepares the existing AI-anxiety and professional-adaptation platform for a public Google Cloud, Firebase Hosting and GoDaddy-domain deployment. The career-planning content, assessment structure and platform modules are preserved.

## Added

- Gmail/SMTP password-reset configuration in the main deployment flow.
- Public `/presentation.pdf` route and links from the header, main page and footer.
- Editable presentation source in `docs/presentation-source/WorkWise-X-Presentation.pptx`.
- Privacy Notice and Terms of Use public views.
- 1200×630 social-preview image, Open Graph/Twitter metadata, robots.txt sitemap reference and sitemap.xml.
- `/readyz` endpoint and expanded health information for email and presentation readiness.
- Project-neutral Firebase and custom-domain helpers.

## Corrected and hardened

- Rejects non-canonical URL-safe Base64 spellings before verifying signed CSRF or session tokens.
- Uses URL fragments for one-time account links rather than query strings.
- Claims reset and verification tokens atomically.
- Invalidates all outstanding reset links and revokes all sessions after password reset.
- Records SMTP failures while preserving the same public reset response for existing and nonexistent accounts.
- Disables console account-link delivery in production.
- Uses `--max-instances` in Cloud Run deployment checks.
- Removes tenant-specific Firebase project configuration from the shareable package.
- Adds automated checks for the PDF, legal views, password-reset revocation, SMTP failure behavior and session-token canonicality.

## Validation status

Local automated tests, catalog validation, JavaScript parsing, shell parsing, simulated Cloud deployment control flow, browser smoke testing and PDF preflight are recorded in `TEST_RESULTS.txt`.

External items still requiring owner confirmation are real Gmail delivery, Firebase custom-domain status, GoDaddy DNS records, TLS certificate issuance and a production-account reset test.
