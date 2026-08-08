# WorkWise-X 3.0.4 — AI Advantage Navigator

WorkWise-X helps people turn anxiety about artificial intelligence into a practical, measurable and responsible professional-development plan. The 3.0.4 public release preserves the existing assessment engine, 28 career pathways, deterministic no-key planning, optional structured AI reports, learning catalog, saved reports, progress workspace, Skill Passport, guided labs, consultant workflow, organization workspace and sourced career intelligence.

This release concentrates on public-launch reliability rather than changing the platform’s educational or career-planning functionality.

## Public-release additions

- Email password recovery through SMTP, including Gmail App Password support.
- Signed, expiring, single-use reset links.
- Reset links carried in the browser URL fragment rather than the query string, reducing exposure in HTTP access logs and referrer data.
- Atomic token claiming so concurrent requests cannot successfully reuse the same reset link.
- All other outstanding reset links and all existing sessions are revoked after a password change.
- Generic reset responses that do not reveal whether an email address has an account.
- SMTP failure recording in the internal email outbox without exposing delivery details to public users.
- Public presentation links on the home page, header and footer.
- Browser-ready PDF at `/presentation.pdf`; editable PPTX source is retained under `docs/presentation-source/`.
- Privacy Notice and Terms of Use views linked from the public site.
- Canonical signed-token checks for CSRF and session cookies.
- `/readyz` storage-readiness endpoint and expanded `/api/health` launch signals.
- Project-neutral Firebase/Cloud Run deployment helpers with no tenant project pinned in the package.

## Core platform scope retained

- 28 profession-specific pathways across 6 sectors.
- Task-based assessment using the user’s responsibilities, tools, experience, work setting, concern and goals.
- Automate / accelerate / human-led / develop opportunity map.
- Conservative productivity estimates and bounded experiments.
- 30/60/90-day action route, adjacent pathways, workplace conversation guidance and portfolio evidence.
- Complete deterministic reports without an OpenAI API key.
- Optional schema-constrained OpenAI reports, text consultation and browser voice consultation.
- Accounts, Firestore persistence, report history, progress tracking and revocable sessions.
- Professional AI Skill Passport with time-limited public sharing.
- 17 guided labs, consultant workflow, organization controls and sourced career intelligence.

## Architecture

```text
Browser
  │ HTTPS through workwise-x.com
  ▼
GoDaddy DNS
  ▼
Firebase Hosting
  │ all-path rewrite; __session forwarded
  ▼
Cloud Run — FastAPI / WorkWise-X
  ├── deterministic planner and optional OpenAI services
  ├── accounts, email recovery, Passport, labs and organizations
  ├── public presentation PDF
  └── readiness, security and quota controls
  ▼
Firestore Native

Secret Manager: session, cron, SMTP and optional OpenAI secrets
Cloud Scheduler: dated career-intelligence maintenance
```

Default application region: `northamerica-northeast2` (Toronto). The default Scheduler location is `northamerica-northeast1` (Montréal).

## Deploy the public release

Upload and extract the ZIP in Google Cloud Shell:

```bash
cd ~
unzip -o workwise-x-v3.0.4-email-reset-presentation-public-ready.zip
cd ~/workwise-x-v3.0.4
chmod +x deploy.sh deploy_firebase_hosting.sh set_public_domain.sh update_*.sh
```

Deploy Cloud Run, Firestore, secrets and Scheduler:

```bash
./deploy.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
```

The script prompts for:

- administrator email, optional;
- Gmail/SMTP sender account;
- SMTP App Password when no enabled SMTP secret exists;
- OpenAI API key, optional.

For Gmail, enable 2-Step Verification and create a Google App Password at:

```text
https://myaccount.google.com/apppasswords
```

Use the 16-character App Password as the SMTP password, not the normal Gmail password.

Deploy Firebase Hosting:

```bash
PUBLIC_DOMAIN="workwise-x.com" \
./deploy_firebase_hosting.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
```

When Firebase shows the custom domain as connected, finalize the canonical public URL:

```bash
./set_public_domain.sh workwise-x.com YOUR_GOOGLE_CLOUD_PROJECT_ID
```

GoDaddy remains the DNS registrar. Enter only the DNS records Firebase displays for the custom domain; do not guess the verification or certificate records.

## Final checks

```bash
curl -fsS https://workwise-x.com/api/health | python3 -m json.tool
curl -fsS https://workwise-x.com/readyz | python3 -m json.tool
curl -sSI https://workwise-x.com/presentation.pdf | grep -iE 'HTTP/|content-type|content-length'
```

The health response should report version `3.0.4`, `password_reset_enabled: true`, `email_delivery_mode: smtp` and `presentation_pdf: true`.

Complete one real browser test before publicity:

1. Register or use an existing approved account.
2. Select **Forgot password**.
3. Confirm that the email arrives, including spam-folder review.
4. Open the link and set a new password.
5. Confirm the old password and any second reset link no longer work.
6. Open `/presentation.pdf` from the public home page.

## Operations helpers

```bash
./update_email_settings.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
./update_openai_secret.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
./update_platform_settings.sh YOUR_GOOGLE_CLOUD_PROJECT_ID
```

## Documentation

- [`RELEASE_NOTES_3.0.4.md`](RELEASE_NOTES_3.0.4.md)
- [`PRE_DEPLOYMENT_AUDIT.md`](PRE_DEPLOYMENT_AUDIT.md)
- [`TEST_RESULTS.txt`](TEST_RESULTS.txt)
- [`docs/FIREBASE_WORKWISE_DEPLOYMENT.md`](docs/FIREBASE_WORKWISE_DEPLOYMENT.md)
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/SECURITY.md`](docs/SECURITY.md)
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md)

## Important launch limits

WorkWise-X provides educational and professional-development guidance, not an employment guarantee. AI output remains subject to human review. Before a large or regulated rollout, obtain independent legal, privacy, accessibility and penetration-testing review. Live Gmail delivery, DNS ownership and certificate issuance can only be confirmed in the deployment owner’s accounts after deployment.
