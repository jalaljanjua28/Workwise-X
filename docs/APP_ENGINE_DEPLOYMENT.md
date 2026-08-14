# WorkWise-X public deployment: App Engine and GoDaddy

This guide deploys WorkWise-X 3.0.4 without pinning the package to one Google Cloud project.

## 1. Extract in Cloud Shell

```bash
cd ~
unzip -o workwise-x-v3.0.4-email-reset-presentation-public-ready.zip
cd ~/workwise-x-v3.0.4
chmod +x deploy.sh set_public_domain.sh update_*.sh
```

## 2. Prepare Gmail password recovery

For a Gmail sender:

1. Enable 2-Step Verification on the sending Google account.
2. Open `https://myaccount.google.com/apppasswords`.
3. Create an App Password named `WorkWise-X SMTP`.
4. Copy the generated 16-character value.
5. Enter it when `deploy.sh` requests the SMTP App Password.

The deployment script removes spaces before storing a Gmail App Password in Secret Manager.

## 3. Deploy the application

```bash
PROJECT_ID="YOUR_GOOGLE_CLOUD_PROJECT_ID"
gcloud config set project "$PROJECT_ID"
./deploy.sh "$PROJECT_ID"
```

Default resources:

- App Engine service: `default`
- App Engine and Firestore region: `northamerica-northeast2`
- Scheduler location: `northamerica-northeast1`
- Runtime identity: `ai-advantage-runtime@PROJECT_ID.iam.gserviceaccount.com`
- Build identity: `ai-advantage-build@PROJECT_ID.iam.gserviceaccount.com`
- SMTP secret: `ai-advantage-smtp-password`

The OpenAI key is optional. Leaving it blank keeps the complete deterministic planning experience while disabling live model analysis and realtime voice.

## 4. Connect the GoDaddy domain

In Google Cloud Console, create an App Engine domain mapping for `workwise-x.com`. Google Cloud displays the exact verification and routing records.

In GoDaddy DNS:

- enter the exact App Engine records;
- remove only records that conflict with Google Cloud’s explicit instructions;
- do not delete mail records used by Gmail or other email services;
- allow time for verification and certificate issuance.

Optionally add `www.workwise-x.com` and redirect it to the apex domain.

When the App Engine domain mapping reports the domain as connected:

```bash
./set_public_domain.sh workwise-x.com "$PROJECT_ID"
```

This updates `PUBLIC_BASE_URL`, verifies the custom domain, and checks the PDF plus public root files.

## 6. Verify the public deployment

```bash
curl -fsS https://workwise-x.com/api/health | python3 -m json.tool
curl -fsS https://workwise-x.com/readyz | python3 -m json.tool
curl -sSI https://workwise-x.com/presentation.pdf | grep -iE 'HTTP/|content-type|content-length'
```

Expected health indicators:

```text
version: 3.0.4
password_reset_enabled: true
email_delivery_mode: smtp
presentation_pdf: true
```

## 7. Test password recovery

Use a real account you control:

1. Select **Forgot password**.
2. Submit the account email.
3. Confirm receipt and inspect spam if needed.
4. Open the link and set a new password.
5. Confirm the old password fails.
6. Confirm a second previously requested reset link also fails.
7. Confirm other signed-in sessions were revoked.

## 8. Operational commands

Read logs:

```bash
gcloud app logs read --service=default \
  --project="$PROJECT_ID" \
  --limit=100
```

Rotate or correct SMTP settings:

```bash
./update_email_settings.sh "$PROJECT_ID"
```

Add or rotate the OpenAI key:

```bash
./update_openai_secret.sh "$PROJECT_ID"
```
