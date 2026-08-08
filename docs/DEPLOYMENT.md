# Google Cloud deployment contract

WorkWise-X deploys as a FastAPI container on Cloud Run, with Firestore Native persistence, Secret Manager credentials, Cloud Scheduler maintenance and Firebase Hosting in front of the service.

## Defaults

- Service: `ai-advantage-navigator`
- Cloud Run / Firestore: `northamerica-northeast2`
- Scheduler: `northamerica-northeast1`
- Public domain target: `workwise-x.com`
- Firebase-compatible session cookie: `__session`
- Maximum instances: 3
- OpenAI: optional
- SMTP: enabled by the main public-deployment flow unless explicitly disabled

## Deploy

```bash
./deploy.sh PROJECT_ID
PUBLIC_DOMAIN="workwise-x.com" ./deploy_firebase_hosting.sh PROJECT_ID
./set_public_domain.sh workwise-x.com PROJECT_ID
```

The scripts are designed to be rerun. Existing service accounts, Firestore data and enabled Secret Manager versions are reused unless rotation is requested.

## Health and readiness

- `/api/health`: application version, storage, AI mode, realtime mode, password-reset capability and presentation presence.
- `/readyz`: durable storage readiness.
- `/presentation.pdf`: public PDF presentation.

## No-key mode

Without an OpenAI key, deterministic assessments and the retained platform modules remain available. Live generated analysis and realtime voice are disabled.

## SMTP

The primary deployment prompts for an SMTP account and App Password. The password is stored in Secret Manager. `update_email_settings.sh` can rotate or correct the configuration later.

## Logs

```bash
gcloud run services logs read ai-advantage-navigator \
  --project=PROJECT_ID \
  --region=northamerica-northeast2 \
  --limit=100
```
