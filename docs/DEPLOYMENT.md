# Google Cloud deployment contract

WorkWise-X deploys as a FastAPI custom runtime on App Engine, with Firestore Native persistence, Secret Manager-backed configuration, and Cloud Scheduler maintenance.

## Defaults

- Service: `default`
- App Engine / Firestore: `northamerica-northeast2`
- Scheduler: `northamerica-northeast1`
- Public domain target: `workwise-x.com`
- Canonical session cookie: `__session`
- Maximum instances: 3
- OpenAI: optional
- SMTP: enabled by the main public-deployment flow unless explicitly disabled

## Deploy

```bash
./deploy.sh PROJECT_ID
./set_public_domain.sh workwise-x.com PROJECT_ID
```

The scripts are designed to be rerun. Existing service accounts, Firestore data and enabled Secret Manager versions are reused unless rotation is requested.

## Health and readiness

- `/api/health`: application version, storage, AI mode, realtime mode, password-reset capability and presentation presence.
- `/readyz`: durable storage readiness.
- `/presentation.pdf`: public PDF presentation.
- `/robots.txt` and `/sitemap.xml`: public crawl metadata served directly by the app.

## No-key mode

Without an OpenAI key, deterministic assessments and the retained platform modules remain available. Live generated analysis and realtime voice are disabled.

## SMTP

The primary deployment prompts for an SMTP account and App Password. The password is stored in Secret Manager and rendered into the deployed App Engine configuration at deploy time. `update_email_settings.sh` can rotate or correct the configuration later.

## Logs

```bash
gcloud app logs read --service=default \
  --project=PROJECT_ID \
  --limit=100
```
