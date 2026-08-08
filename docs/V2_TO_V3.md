# Upgrading from V2 to V3

V3 is designed to deploy over the V2 Cloud Run service and default Firestore database without a destructive migration command.

## Preserved interfaces

- Existing registration, login, logout and session paths.
- Assessment create/list/read paths.
- Report schema compatibility and migration defaults.
- Progress read/write paths.
- Catalog, consultation, feedback and realtime paths.
- Existing career, tool and resource IDs.
- Existing service name, runtime service-account name and Secret Manager names by default.

## Additive data

V3 adds user consent/verification/status fields with defaults, tracked sessions, one-time auth tokens and generic platform collections. Existing users can sign in. Their next password-authenticated login creates a tracked session and raises the account authentication generation. A legacy stateless V1/V2 cookie is accepted only before that first V3 login; it is rejected afterward and is also invalidated by a password reset or password change.

SQLite development databases are upgraded in place with `CREATE TABLE IF NOT EXISTS` and guarded column additions. Firestore requires no global schema operation.

## Recommended production upgrade

1. Export or back up Firestore.
2. Download and inspect the V3 package and settings.
3. Run all local tests.
4. Deploy V3 with the same project, region and service name:

```bash
cd workwise-x-v3.0.4
./deploy.sh YOUR_PROJECT_ID
```

5. Confirm `/api/health` reports `3.0.4`.
6. Sign in with an existing V2 account.
7. Reopen an existing report and save progress.
8. Assign at least one administrator email and confirm removing it from `ADMIN_EMAILS` revokes access on the next request.
9. Test an evidence record, lab attempt and revocable Passport share.
10. Configure and test SMTP before setting `REQUIRE_EMAIL_VERIFICATION=true`.

## Rollback warning

V3 writes fields and collections unknown to V2. V2 will generally ignore separate collections, but it may not understand every updated user/report field or profession value. After V3 receives user activity, prefer fixing forward. A rollback should use a known-compatible application revision and a pre-upgrade data backup.
