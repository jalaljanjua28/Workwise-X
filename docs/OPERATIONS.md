# Operations

## Daily

- Review Cloud Run errors and quota-denial spikes.
- Inspect new consultant applications and suspicious account activity.
- Confirm scheduled intelligence expiry executions.

## Weekly

- Review feedback calibration averages and open findings.
- Review Passport reports or abuse complaints.
- Check usage against the global AI ceiling and Cloud Run instance limit.
- Confirm learning/tool links used in active content overrides.

## Monthly

- Review all published intelligence items approaching `reviewed_at` or `expires_at` thresholds.
- Sample profession reports against qualified human judgment.
- Review consultant qualifications, conflict disclosures and accepting-booking status.
- Export or back up Firestore according to the deployment owner’s recovery policy.
- Review administrator membership and disable unused accounts/sessions.
- Rotate long-lived secrets, including the cron credential, according to organizational policy and update both Cloud Run and Scheduler together.

## Incident controls

- Disable live AI by setting `AI_ENABLED=false,REALTIME_ENABLED=false` without disabling deterministic reports.
- Set `MAX_INSTANCES=1` and lower global quotas during unexpected spend. A quota value of zero intentionally pauses that operation until configuration is restored.
- Suspend a consultant or user through the admin console.
- Archive or expire an intelligence item immediately.
- Remove a content override to return to the bundled reviewed item.
- Revoke Passport shares and account sessions.

## Observability gaps before large launch

The package emits structured-enough application logs and audit records, but it does not provision custom Cloud Monitoring alerts, a SIEM, external uptime checks, trace sampling, backup schedules or a support ticket system. Add those according to organization scale and regulatory obligations.

## Configuration guardrails

The deployment helpers validate numeric scaling/quota inputs before calling Google Cloud. Cloud Run maximum instances and concurrency must be at least one, organization aggregates require at least two members, and mandatory email verification cannot be enabled while email delivery is disabled. Initial deployment supports disabled or console email; use `update_email_settings.sh` to configure SMTP and store its password in Secret Manager.

## Public password-recovery operations

Use `update_email_settings.sh PROJECT_ID` to rotate the SMTP App Password or correct the sender configuration. For Gmail, use `smtp.gmail.com`, port `587`, STARTTLS and a Google App Password. Never place the normal Gmail password in an environment variable or source file.

After an email configuration change, verify:

```bash
curl -fsS https://workwise-x.com/api/health | python3 -m json.tool
```

Then perform a real reset with an account controlled by the operator. Application health proves configuration is present; it does not prove Gmail accepted or delivered the message.

The `email_outbox` collection records `queued`, `sent`, `failed`, `logged` or `disabled` delivery state without storing the raw reset URL.
