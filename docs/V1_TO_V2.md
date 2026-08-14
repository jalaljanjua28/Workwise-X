# Upgrading from V1 to V2

V2 is designed to deploy over the V1 hosted service and reuse its Firestore data without a destructive migration.

## Compatibility provided

- V1 assessment profiles remain valid. New fields—industry, work setting, repetitive hours and AI-policy status—have conservative defaults when absent.
- V1 responsibility values remain in the V2 enum.
- V1 saved reports are expanded when read with default V2 productivity, experiment, pathway, workplace-conversation and progress-metric sections.
- Existing users, password hashes, assessment IDs and feedback records are retained.
- V2 creates a new per-user `progress` subcollection only when a user saves roadmap progress.

## Upgrade procedure

From the V2 folder, use the same project, service and runtime service-account names used by V1:

```bash
./deploy.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
```

By default the service name remains `ai-advantage-navigator`, so the hosted deployment creates a new revision and moves traffic after the deployment succeeds.

Before a production upgrade, export Firestore or create an appropriate backup under your organization’s recovery policy. Test the upgrade in a separate project when the existing deployment contains important user data.

## Important rollback note

The V2 reader understands V1 records. The V1 reader does not understand every new V2 report field or profile value. After users create V2 reports, rolling the service back to V1 may fail when those records are opened. Prefer fixing forward or restoring a pre-upgrade data backup.

## What users will notice

- Seven software/IT pathways become twenty-eight multi-career pathways.
- The assessment adds work setting, industry, repetitive hours and AI-policy status.
- Reports add productivity experiments, adjacent career pathways, a workplace/client pilot script and measurable proof metrics.
- Signed-in reports include a roadmap completion and evidence workspace.
