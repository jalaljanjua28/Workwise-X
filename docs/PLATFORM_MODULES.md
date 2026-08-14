# V3 platform modules

V3 implements the first six platform phases over one authentication, catalog, persistence, policy and audit foundation. The modules exchange identifiers rather than duplicating user or profession records.

## 1. Trust and administration

Account registration records terms, privacy and professional-data consent versions. Passwords use Argon2. Successful login creates a server-tracked session record and a signed HttpOnly cookie; sessions can be individually revoked. A legacy signed cookie remains readable only until the account completes its first V3 password-authenticated login or changes credentials. Verification and reset use hashed, single-use, expiring tokens. Production delivery can be disabled or SMTP-backed.

Administrators are resolved from `ADMIN_EMAILS`, not from a user-supplied registration field. They can review consultants, disable accounts, publish catalog overrides, publish dated intelligence, inspect aggregate calibration and read audit events.

Quotas are persisted so multiple App Engine instances share the same accounting. Identity and global counters are committed in one storage transaction, avoiding a partial charge when one ceiling fails. In-memory fixed-window limits still protect burst-prone authentication and model endpoints.

## 2. AI Skill Passport

An evidence item records:

- professional track and evidence type;
- original problem;
- AI contribution;
- human contribution;
- verification performed;
- final result;
- baseline and final time where supplied;
- correction count and skills;
- privacy confirmation;
- lifecycle status and review fields.

Users can draft, submit, edit and delete their own evidence. A consultant or permitted reviewer can add review information. Public shares store only a hash of the raw token in a hash-addressed record and can be revoked or allowed to expire. Public responses include selected evidence and endorsements but not the account email.

## 3. Guided labs

Lab definitions are curated JSON plus optional reviewed administrator overrides. Hidden scoring keywords stay server-side. The browser receives scenario, deliverables, criteria, checklist and privacy guidance. A submission is scored against completion, response detail, rubric terms, reflection and privacy confirmation. A pass creates submitted Passport evidence; it does not bypass independent review.

## 4. Consultant workflow

A signed-in user can apply with qualifications, experience, supported tracks, languages, meeting URL and conflict statement. Applications are not public until an administrator approves them. Booking records preserve both learner and consultant ownership, requested times, status and consent to share a report. A server-side state machine prevents invalid reversals. Review and endorsement require an accepted or completed booking with the evidence owner and a track included in the consultant’s approved profile.

The base catalog contains showcase records with `accepting_bookings=false`; they explain the intended marketplace without representing fictional people as verified providers.

## 5. Organizations

An organization has an owner, rotating invite code and policy. Invite hashes have direct lookup records, so joining does not depend on scanning every organization; a bounded legacy fallback backfills earlier preview records. Membership roles are owner, administrator, reviewer and member. Policies specify approved tools, prohibited data categories, mandatory review and free-form guidance. Assignments target labs and professional tracks.

The dashboard calculates only aggregates. It suppresses metrics below `MINIMUM_ORG_AGGREGATE_MEMBERS`. It never returns individual report narratives, concerns, evidence or consultation content.

## 6. Career intelligence

Each item has an attributable HTTPS source, strict ISO publication/review/expiry ordering, profession/sector scope, implications, actions and confidence. Only published and unexpired items appear publicly, and internal author identifiers are removed. Administrators can create, update, draft, publish, expire or archive records. The expiry route can be called by a platform administrator or by Cloud Scheduler using the separately stored cron secret.

## Shared invariants

- A career track ID always resolves through the same 28-track catalog.
- All state-changing browser requests use CSRF protection.
- Ownership and organization role checks occur on the server.
- External links must use HTTPS, except explicit localhost development links.
- Public identifiers do not grant write permission.
- AI model output cannot invent catalog links or silently verify evidence.
- All six modules work when OpenAI integration is disabled.
