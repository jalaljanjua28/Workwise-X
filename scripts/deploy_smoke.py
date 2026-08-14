#!/usr/bin/env python3
"""Exercise deploy.sh end to end with deterministic fake gcloud and curl CLIs.

This does not replace a real Google Cloud deployment. It verifies shell control flow,
required service configuration, App Engine deployment arguments, Scheduler
configuration and post-deploy health checks without needing credentials or creating
cloud resources.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


GCLOUD = r'''#!/usr/bin/env bash
set -euo pipefail
printf '%q ' "$@" >> "${MOCK_GCLOUD_LOG:?}"
printf '\n' >> "${MOCK_GCLOUD_LOG:?}"

if [[ "${1:-}" == "auth" && "${2:-}" == "list" ]]; then
  echo "deployer@example.com"
  exit 0
fi

if [[ "${1:-}" == "iam" && "${2:-}" == "service-accounts" && "${3:-}" == "describe" ]]; then
  exit 1
fi

if [[ "${1:-}" == "firestore" && "${2:-}" == "databases" && "${3:-}" == "describe" ]]; then
  exit 1
fi

if [[ "${1:-}" == "secrets" && "${2:-}" == "describe" ]]; then
  exit 1
fi

if [[ "${1:-}" == "secrets" && "${2:-}" == "create" ]]; then
  cat >/dev/null || true
  exit 0
fi

if [[ "${1:-}" == "secrets" && "${2:-}" == "versions" && "${3:-}" == "list" ]]; then
  echo "projects/mock/secrets/${4:-secret}/versions/1"
  exit 0
fi

if [[ "${1:-}" == "secrets" && "${2:-}" == "versions" && "${3:-}" == "access" ]]; then
  echo "mock-cron-secret-for-deploy-smoke"
  exit 0
fi

if [[ "${1:-}" == "app" && "${2:-}" == "describe" ]]; then
  if [[ "$*" == *"value(defaultHostname)"* ]]; then
    echo "mock-project-123.northamerica-northeast2.r.appspot.com"
  else
    echo "{}"
  fi
  exit 0
fi

if [[ "${1:-}" == "scheduler" && "${2:-}" == "jobs" && "${3:-}" == "describe" ]]; then
  [[ "${MOCK_SCHEDULER_EXISTS:-false}" == "true" ]] && exit 0
  exit 1
fi

# All mutating and informational commands not handled above succeed silently.
exit 0
'''


CURL = r'''#!/usr/bin/env bash
set -euo pipefail
joined="$*"
if [[ "$joined" == *"/api/health"* ]]; then
  printf '%s' '{"ok":true,"version":"3.0.4","ai_mode":"fallback","realtime":false,"presentation_pdf":true,"password_reset_enabled":true}'
  exit 0
fi
if [[ "$joined" == *"/api/platform"* ]]; then
  printf '%s' '{"version":"3.0.4","modules":["passport","labs","consultants","organizations","intelligence","administration"]}'
  exit 0
fi
if [[ "$joined" == *"/readyz"* ]]; then
  printf '%s' '{"ok":true,"storage":"firestore"}'
  exit 0
fi
if [[ "$joined" == *"/presentation.pdf"* ]]; then
  printf '%s' '200'
  exit 0
fi
if [[ "$joined" == *"/robots.txt"* ]]; then
  printf '%s' '200'
  exit 0
fi
if [[ "$joined" == *"/sitemap.xml"* ]]; then
  printf '%s' '200'
  exit 0
fi
exit 22
'''


def fail(message: str, completed: subprocess.CompletedProcess[str] | None = None) -> None:
    detail = message
    if completed is not None:
        detail += f"\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    raise SystemExit(f"Deployment smoke failed: {detail}")


def main() -> None:
    bash = shutil.which("bash")
    if not bash:
        print("Deployment smoke skipped: bash is not available in this environment.")
        return
    with tempfile.TemporaryDirectory(prefix="ai-advantage-deploy-smoke-") as temporary:
        root = Path(temporary)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        log_path = root / "gcloud.log"
        for name, content in (("gcloud", GCLOUD), ("curl", CURL)):
            path = bin_dir / name
            path.write_text(content, encoding="utf-8")
            path.chmod(0o755)

        env = os.environ.copy()
        env.update(
            {
                "PATH": f"{bin_dir}:{env.get('PATH', '')}",
                "MOCK_GCLOUD_LOG": str(log_path),
                "ADMIN_EMAILS": "admin@example.com",
                "ENABLE_SCHEDULER": "true",
                "EMAIL_DELIVERY_MODE": "smtp",
                "SMTP_USERNAME": "sender@example.com",
                "SMTP_PASSWORD": "mock-gmail-app-password",
                "EMAIL_FROM": "WorkWise-X <sender@example.com>",
                "REQUIRE_EMAIL_VERIFICATION": "false",
                "RUN_RELEASE_CHECKS": "false",
            }
        )
        env.pop("OPENAI_API_KEY", None)

        completed = subprocess.run(
            [bash, "deploy.sh", "mock-project-123"],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if completed.returncode != 0:
            fail("deploy.sh returned a non-zero status", completed)

        combined = completed.stdout + completed.stderr
        required_output = (
            "Deploying WorkWise-X V3.0.4",
            "Deployment complete: https://mock-project-123.northamerica-northeast2.r.appspot.com",
            "Password-reset email is enabled through smtp.gmail.com.",
            "Built-in planning mode is enabled",
        )
        missing_output = [item for item in required_output if item not in combined]
        if missing_output:
            fail("missing expected output: " + ", ".join(missing_output), completed)

        log = log_path.read_text(encoding="utf-8")
        required_fragments = (
            "services enable",
            "firestore databases create",
            "--location=northamerica-northeast2",
            "app deploy",
            "app describe",
            "secrets versions access 1 --secret=ai-advantage-session-secret",
            "secrets versions access 1 --secret=ai-advantage-cron-secret",
            "secrets versions access 1 --secret=ai-advantage-smtp-password",
            "scheduler jobs create http ai-advantage-intelligence-expiry",
            "--location=northamerica-northeast1",
            "/api/cron/intelligence/expire",
        )
        missing = [fragment for fragment in required_fragments if fragment not in log]
        if missing:
            fail("gcloud command contract is missing: " + ", ".join(missing), completed)

        forbidden = ("OPENAI_API_KEY=", "sk-", "mock-gmail-app-password")
        present = [fragment for fragment in forbidden if fragment in log]
        if present:
            fail("no-key deployment leaked or mapped an OpenAI credential: " + ", ".join(present))
        if "--headers=X-Cron-Secret=" not in log or "--update-headers=" in log:
            fail("Scheduler create path did not use only --headers", completed)

        # Re-run with an existing Scheduler job to exercise the update-only CLI syntax.
        log_path.write_text("", encoding="utf-8")
        update_env = dict(env)
        update_env["MOCK_SCHEDULER_EXISTS"] = "true"
        updated = subprocess.run(
            [bash, "deploy.sh", "mock-project-123"],
            cwd=ROOT,
            env=update_env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if updated.returncode != 0:
            fail("deploy.sh existing-Scheduler update returned a non-zero status", updated)
        update_log = log_path.read_text(encoding="utf-8")
        update_required = (
            "scheduler jobs update http ai-advantage-intelligence-expiry",
            "--update-headers=X-Cron-Secret=mock-cron-secret-for-deploy-smoke\\,Content-Type=application/json",
        )
        update_missing = [item for item in update_required if item not in update_log]
        if update_missing:
            fail("Scheduler update contract is missing: " + ", ".join(update_missing), updated)
        if "scheduler jobs create http" in update_log:
            fail("existing Scheduler job unexpectedly used the create path", updated)

        # Invalid scaling configuration must fail before any cloud command runs.
        log_path.write_text("", encoding="utf-8")
        invalid_env = dict(env)
        invalid_env["MAX_INSTANCES"] = "0"
        invalid = subprocess.run(
            [bash, "deploy.sh", "mock-project-123"],
            cwd=ROOT,
            env=invalid_env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if invalid.returncode == 0 or "MAX_INSTANCES must be at least 1" not in invalid.stderr:
            fail("invalid scaling input was not rejected before deployment", invalid)
        if log_path.read_text(encoding="utf-8").strip():
            fail("invalid configuration reached gcloud instead of failing locally", invalid)

    print(
        "Deployment smoke passed: configuration guardrails, Firestore, Secret Manager, "
        "App Engine deploy, public URL update, Scheduler and health checks followed "
        "the V3 contract."
    )


if __name__ == "__main__":
    main()
