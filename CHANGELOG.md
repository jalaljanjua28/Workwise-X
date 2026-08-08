# Changelog

## 3.0.4 — 2026-08-03

### Public email recovery, presentation and launch hardening

- Integrated Gmail/SMTP password recovery into the primary Cloud deployment flow and stored the SMTP password in Secret Manager.
- Added a public eight-page presentation PDF, editable PPTX source and presentation links in the header, home page and footer.
- Added public Privacy Notice and Terms of Use views and standardized WorkWise-X branding.
- Moved one-time account tokens to URL fragments, atomically claimed them and invalidated every other reset token plus all sessions after a password change.
- Rejected non-canonical URL-safe Base64 encodings before signed CSRF and session-token verification.
- Recorded SMTP failures without changing the generic public reset response or exposing token URLs in production.
- Added `/readyz`, expanded health signals and deployment checks for password recovery and the PDF.
- Removed tenant-specific project pinning and corrected current Cloud Run maximum-instance validation.
- Expanded the automated release suite to 36 tests and added browser, deployment and PDF validation.

## 3.0.3 — 2026-07-30

### WorkWise-X and Firebase Hosting compatibility

- Changed the active production session cookie to Firebase Hosting's permitted `__session` name while retaining direct-Cloud-Run migration reads for the previous cookie.
- Replaced the second CSRF cookie with a signed, session-bound token sent in the existing `X-CSRF-Token` header.
- Added Firebase Hosting rewrite configuration, project mapping, deployment helper, custom-domain helper and a live temporary-account cookie smoke test.
- Added explicit 48-second/no-retry OpenAI deployment settings so deterministic fallback can complete before Firebase Hosting's 60-second request deadline.
- Expanded the automated suite to 33 tests, including production cookie flags and Firebase proxy behavior.
- Preserved all Firestore records and application data contracts; no migration command is required.

## 3.0.2 — 2026-07-28

### Real-deployment compatibility patch

- Replaced the deployment acceptance route `/healthz` with `/api/health` after the
  former returned a Google Frontend 404 in the first real Cloud Run rollout while
  the application home page and platform API were healthy.
- Corrected Cloud Scheduler redeployment syntax: new jobs use `--headers`, while
  existing jobs use the current `--update-headers` flag.
- Expanded deployment smoke validation to exercise both first-time Scheduler
  creation and subsequent Scheduler update paths.
- Added package regression checks that reject the retired health path or incorrect
  Scheduler header flags.
- Preserved all 28 career paths, content, application features, data contracts and
  security behavior from 3.0.1 without content or schema changes.

## 3.0.1 — 2026-07-28

### Deployment-readiness and content-quality patch

- Audited all 28 career pathways, six sector groupings, adjacent-path links,
  catalog scopes and portfolio structures before public deployment.
- Replaced repeated fallback headlines, task explanations, productivity
  experiments, workplace pilots, 30/60/90-day roadmaps, weekly routines and
  next actions with profession-specific guidance drawn from each reviewed track.
- Resolved tool and learning-resource identifiers to readable names in user-facing
  roadmap content.
- Preserved standardized privacy rules, safety boundaries and educational
  disclaimers as deliberate platform controls rather than treating them as
  removable duplication.
- Added regression coverage for career-sector ordering, exact catalog completeness,
  internal list duplication, adjacent-path validity, narrative uniqueness and
  profession-specific report output.
- Expanded the automated suite from 28 to 30 tests and strengthened catalog
  validation so missing or repeated career material blocks a future release.
- Replaced a shared HubSpot academy landing page with the distinct official sales
  and marketing course pages; refreshed the OECD intelligence seed to the 2026
  occupational-exposure measure and marked NIST AI RMF 1.0 as under revision.

## 3.0.0 — 2026-07-26

### Preserved

- All V2 assessment, 28-track catalog, report, productivity, experiment, roadmap, pathway, workplace-script, portfolio, resource, history, progress, consultation and optional voice functionality.
- V1/V2 report and session migration paths.
- Complete deterministic no-key operation.

### Added

- Email verification, password recovery, tracked/revocable sessions, profile/consent controls, data export and deletion.
- Administrator console for consultant review, accounts, content overrides, calibration, intelligence and audit history.
- Durable per-identity quotas, daily global AI ceiling and deployment scaling controls.
- Professional AI Skill Passport with evidence lifecycle, reviews, endorsements and revocable public shares.
- 17 profession-specific guided labs with synthetic scenarios and deterministic rubric scoring.
- Consultant application, approval, booking, completion, review and endorsement workflow.
- Organization workspaces, role-based membership, invite rotation, AI policy, assignments and privacy-suppressed aggregate dashboard.
- Sourced, dated career intelligence feed with editorial status and scheduled expiry.
- Unified V3 platform interface and responsive styles.
- Google Cloud Scheduler and SMTP configuration helpers.
- Additional platform, migration, catalog, security and operations documentation.

### Security and stability

- Additive SQLite and Firestore data model.
- Hashed single-use account and share tokens.
- Server-only provider secrets.
- Ownership and organization role enforcement.
- Public data minimization and aggregate privacy threshold.
- Atomic identity/global quota consumption prevents partial usage charges when either ceiling is exceeded.
- Legacy stateless cookies are invalidated after the first V3 password login or credential change; administrator access is always re-derived from the current `ADMIN_EMAILS` configuration.
- Consultant evidence review requires an approved track plus an accepted/completed platform booking, and booking state transitions are server-enforced.
- Account exports cover learner, consultant and organization relationships while omitting password, token, public-share and IP hashes.
- Public consultant, Passport and intelligence responses omit internal user/author identifiers; intelligence dates are strictly ordered.
- New Passport shares and organization invite codes use hash-addressed lookup records, avoiding global collection scans while retaining migration fallbacks for earlier V3 preview data.
- Deployment and settings helpers reject invalid instance, concurrency, aggregate-privacy and email-verification combinations before modifying cloud resources.
- Expanded release verification, browser smoke validation and an end-to-end deployment-script simulation covering Firestore, Secret Manager, Cloud Run source deployment, Scheduler and health checks.

## 2.0.0 — 2026-07-25

- Expanded from 7 software/IT pathways to 28 pathways in 6 sectors.
- Added productivity estimates, experiments, adjacent pathways, workplace scripts and saved action progress.
- Added curated multi-career tools and learning resources.

## 1.0.0 — 2026-07-25

- Initial Google Cloud deployable software and IT career navigator.
