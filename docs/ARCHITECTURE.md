# Architecture

## Design goal

The platform must remain useful without an API key, preserve V2 reports, support multiple professions, prevent invented recommendations, separate automated feedback from independent verification and scale on App Engine without turning every module into an isolated service.

## Runtime layers

### Browser

A server-hosted single-page application uses semantic HTML, plain JavaScript and one shared stylesheet. `app.js` owns the retained V2 assessment/report/history/consultation experience. `platform.js` owns phases 1–6 and receives the same session, API, catalog, navigation and notification helpers. The browser never receives provider secrets.

### FastAPI application

`main.py` constructs shared services and retains V2 routes. `platform_routes.py` registers additive account, Passport, lab, consultant, organization, intelligence and administration routes. Both route groups use the same storage, session manager, CSRF, security middleware and catalog.

### Deterministic planner and optional OpenAI layer

The deterministic planner always builds a complete profession-specific report. When configured, the OpenAI service requests the strict `CareerReport` Pydantic schema, normalizes all recommended tool/resource identifiers against the reviewed catalog and falls back to the deterministic report on provider failure. Text consultation and realtime voice are optional and quota-controlled.

### Persistence

The `Storage` interface exposes explicit V2 account/assessment/progress methods plus generic V3 entity methods, token/session operations and atomic quota counters.

- Local development and tests use SQLite with additive schema upgrades.
- Google Cloud uses Firestore Native.
- Secrets are mounted from Secret Manager.

V3 entity groups include sessions, auth tokens, Passport evidence/shares, lab attempts, consultants, bookings, endorsements, organizations, organization-invite indexes, memberships, assignments, intelligence, content overrides, calibration notes, audit events, email outbox metadata and quota counters.

### Cloud operations

App Engine deploys the included custom runtime and runs one Uvicorn worker per instance. Durable state is external, so instances can scale horizontally. Cloud Scheduler calls the intelligence expiry endpoint daily. Application ceilings and App Engine maximum instances provide separate cost controls.

## Request flow: assessment

1. Browser validates the profile and sends CSRF-protected JSON.
2. Burst rate limits are checked, then the durable identity-month and global-day quota counters are consumed atomically.
3. The deterministic planner creates a complete baseline report.
4. If enabled, OpenAI produces a schema-constrained candidate.
5. Recommendation IDs are normalized against the curated catalog.
6. A signed-in user’s report is stored; guest reports remain transient.
7. The V2 report renderer and V3 progress platform use the same record.

## Request flow: lab to Passport

1. Browser requests a public lab definition; hidden scoring terms are removed.
2. Signed-in user submits a response, completed checklist, reflection and privacy confirmation.
3. Server evaluates deterministic rubric components and stores an attempt.
4. A passing attempt creates a submitted Passport evidence record.
5. The owner can request review; verification or endorsement requires a separate permitted actor.

## Request flow: public Passport

1. Owner creates a time-limited share.
2. Server returns the raw token once and stores only its cryptographic hash in a hash-addressed record.
3. A public visitor presents the raw token.
4. Server performs a direct lookup, checks hash, status and expiry, then emits an intentionally limited representation. A bounded scan remains only as a migration fallback for earlier V3 preview records.
5. Owner can revoke the share without changing evidence records.

## Compatibility

Pydantic pre-validation expands older report records with safe defaults. SQLite migrations are additive. A V1/V2 stateless cookie can bridge the upgrade only until the account completes its first V3 password login; later credential events also invalidate the legacy path. New logins create tracked V3 sessions. Existing route paths are not renamed.
