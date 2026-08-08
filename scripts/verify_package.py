#!/usr/bin/env python3
from __future__ import annotations

import compileall
import json
import re
import shutil
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import __version__  # noqa: E402
from app.config import Settings  # noqa: E402

EXPECTED_VERSION = "3.0.4"


class AssetCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.scripts: list[str] = []
        self.stylesheets: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        element_id = values.get("id")
        if element_id:
            self.ids.append(str(element_id))
        if tag == "script" and values.get("src"):
            self.scripts.append(str(values["src"]))
        if tag == "link" and values.get("rel") == "stylesheet" and values.get("href"):
            self.stylesheets.append(str(values["href"]))
        if tag == "a" and values.get("href"):
            self.links.append(str(values["href"]))


def fail(message: str) -> None:
    raise SystemExit(f"Package verification failed: {message}")


def run(command: list[str]) -> None:
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    if completed.returncode != 0:
        output = (completed.stdout + "\n" + completed.stderr).strip()
        fail(f"{' '.join(command)}\n{output}")


def require_files() -> None:
    required = [
        "VERSION",
        ".env.example",
        ".gitignore",
        ".dockerignore",
        ".gcloudignore",
        ".firebaserc",
        "Dockerfile",
        "Makefile",
        "Procfile",
        "README.md",
        "CHANGELOG.md",
        "TEST_RESULTS.txt",
        "PRE_DEPLOYMENT_AUDIT.md",
        "RELEASE_NOTES_3.0.4.md",
        "firebase.json",
        "deploy.sh",
        "deploy_firebase_hosting.sh",
        "set_public_domain.sh",
        "update_openai_secret.sh",
        "update_email_settings.sh",
        "update_platform_settings.sh",
        "firebase-public/robots.txt",
        "firebase-public/sitemap.xml",
        "docs/FIREBASE_WORKWISE_DEPLOYMENT.md",
        "docs/presentation-source/WorkWise-X-Presentation.pptx",
        "app/static/presentation.pdf",
        "app/static/assets/social-preview.png",
        "scripts/firebase_cookie_smoke.py",
        "scripts/browser_smoke.py",
        "scripts/deploy_smoke.py",
        "scripts/validate_catalog.py",
        "scripts/verify_package.py",
        "tests/test_api.py",
        "tests/test_firebase_hosting.py",
        "tests/test_platform.py",
        "tests/test_public_release.py",
        "app/main.py",
        "app/platform_routes.py",
        "app/security.py",
        "app/services/email_service.py",
        "app/storage/local.py",
        "app/storage/firestore.py",
        "app/static/index.html",
        "app/static/css/styles.css",
        "app/static/js/app.js",
        "app/static/js/platform.js",
    ]
    missing = [relative for relative in required if not (ROOT / relative).is_file()]
    if missing:
        fail("missing required files: " + ", ".join(missing))


def verify_version() -> None:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    settings = Settings(environment="test", ai_enabled=False, realtime_enabled=False, _env_file=None)
    values = {"VERSION": version, "app": __version__, "settings": settings.app_version}
    if len(set(values.values())) != 1 or version != EXPECTED_VERSION:
        fail("version mismatch: " + ", ".join(f"{key}={value!r}" for key, value in values.items()))
    if settings.app_name != "WorkWise-X":
        fail(f"unexpected application name: {settings.app_name!r}")


def verify_python_javascript_and_shell() -> None:
    for folder in ("app", "tests", "scripts"):
        if not compileall.compile_dir(ROOT / folder, quiet=1):
            fail(f"Python compilation failed in {folder}")
    run([sys.executable, "scripts/validate_catalog.py"])
    run([sys.executable, "scripts/deploy_smoke.py"])
    for script in (
        "deploy.sh",
        "update_openai_secret.sh",
        "update_email_settings.sh",
        "update_platform_settings.sh",
        "run_local.sh",
        "deploy_firebase_hosting.sh",
        "set_public_domain.sh",
    ):
        run(["bash", "-n", script])
    if shutil.which("node"):
        run(["node", "--check", "app/static/js/app.js"])
        run(["node", "--check", "app/static/js/platform.js"])


def verify_frontend_and_presentation() -> None:
    index = ROOT / "app/static/index.html"
    parser = AssetCollector()
    parser.feed(index.read_text(encoding="utf-8"))
    duplicates = sorted({item for item in parser.ids if parser.ids.count(item) > 1})
    if duplicates:
        fail("duplicate HTML IDs: " + ", ".join(duplicates))

    required_views = {
        "view-home",
        "view-assessment",
        "view-results",
        "view-resources",
        "view-history",
        "view-platform",
        "view-passport",
        "view-labs",
        "view-consultants",
        "view-organizations",
        "view-intelligence",
        "view-account",
        "view-admin",
        "view-public-passport",
        "view-privacy",
        "view-terms",
    }
    missing_views = sorted(required_views - set(parser.ids))
    if missing_views:
        fail("missing interface views: " + ", ".join(missing_views))
    if parser.links.count("/presentation.pdf") < 2:
        fail("the public presentation is not linked from both the header/main experience and footer")

    index_text = index.read_text(encoding="utf-8")
    for metadata in (
        'property="og:image" content="https://workwise-x.com/static/assets/social-preview.png"',
        'name="twitter:card" content="summary_large_image"',
    ):
        if metadata not in index_text:
            fail(f"public social-preview metadata is missing: {metadata}")

    assets = [*parser.scripts, *parser.stylesheets]
    expected_assets = {"/static/css/styles.css", "/static/js/app.js", "/static/js/platform.js"}
    if not expected_assets.issubset(set(assets)):
        fail("index.html is missing one or more required assets")
    for asset in assets:
        if not asset.startswith("/static/"):
            fail(f"unexpected external or non-static asset: {asset}")
        path = ROOT / "app/static" / asset.removeprefix("/static/")
        if not path.is_file():
            fail(f"HTML references missing asset: {asset}")

    for filename in ("app.js", "platform.js"):
        js = (ROOT / "app/static/js" / filename).read_text(encoding="utf-8")
        for unsafe in (".innerHTML", "document.write(", "eval("):
            if unsafe in js:
                fail(f"{filename} contains unsafe sink {unsafe}")

    css = (ROOT / "app/static/css/styles.css").read_text(encoding="utf-8")
    stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    if stripped.count("{") != stripped.count("}"):
        fail("CSS braces are unbalanced")

    pdf = ROOT / "app/static/presentation.pdf"
    if pdf.stat().st_size < 10_000 or not pdf.read_bytes().startswith(b"%PDF"):
        fail("presentation.pdf is missing or invalid")
    pptx = ROOT / "docs/presentation-source/WorkWise-X-Presentation.pptx"
    if not zipfile.is_zipfile(pptx):
        fail("presentation source is not a valid PPTX package")

    social = ROOT / "app/static/assets/social-preview.png"
    if social.stat().st_size < 20_000 or not social.read_bytes().startswith(b"\x89PNG"):
        fail("social preview image is missing or invalid")
    robots = (ROOT / "firebase-public/robots.txt").read_text(encoding="utf-8")
    sitemap = (ROOT / "firebase-public/sitemap.xml").read_text(encoding="utf-8")
    if "https://workwise-x.com/sitemap.xml" not in robots or "https://workwise-x.com/" not in sitemap:
        fail("robots.txt and sitemap.xml are not aligned with the public domain")


def verify_catalog_files() -> None:
    expected_minimums = {
        "tracks.json": 28,
        "tools.json": 37,
        "resources.json": 52,
        "labs.json": 17,
        "consultants.json": 3,
        "intelligence.json": 8,
    }
    for filename, minimum in expected_minimums.items():
        path = ROOT / "app/data" / filename
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list) or len(payload) < minimum:
            fail(f"{filename} does not meet the expected public catalog minimum of {minimum}")


def verify_deployment_contract() -> None:
    deploy = (ROOT / "deploy.sh").read_text(encoding="utf-8")
    required_fragments = (
        "gcloud run deploy",
        "--source=.",
        "--max-instances=",
        "SCHEDULER_LOCATION",
        "firestore.googleapis.com",
        "secretmanager.googleapis.com",
        "cloudscheduler.googleapis.com",
        "SESSION_SECRET",
        "CRON_SECRET",
        "SMTP_PASSWORD",
        "EMAIL_DELIVERY_MODE",
        "SESSION_COOKIE_NAME=__session",
        "PUBLIC_BASE_URL",
        "/api/cron/intelligence/expire",
        "/api/health",
        "/readyz",
        "/presentation.pdf",
        '"version":"3.0.4"',
    )
    missing = [fragment for fragment in required_fragments if fragment not in deploy]
    if missing:
        fail("deployment script is missing: " + ", ".join(missing))
    if "--max=" in deploy:
        fail("deployment script contains the obsolete --max flag")
    if '--update-headers="X-Cron-Secret=' not in deploy or '--headers="X-Cron-Secret=' not in deploy:
        fail("Scheduler create/update credential headers are incomplete")

    firebase = json.loads((ROOT / "firebase.json").read_text(encoding="utf-8"))
    rewrite = firebase["hosting"]["rewrites"][0]
    run_config = rewrite.get("run", {})
    if rewrite.get("source") != "**":
        fail("Firebase Hosting does not rewrite all application paths")
    if run_config.get("serviceId") != "ai-advantage-navigator":
        fail("Firebase Hosting targets the wrong Cloud Run service")
    if run_config.get("region") != "northamerica-northeast2":
        fail("Firebase Hosting targets the wrong Cloud Run region")

    firebaserc = json.loads((ROOT / ".firebaserc").read_text(encoding="utf-8"))
    if firebaserc.get("projects"):
        fail(".firebaserc must not leak or pin a tenant project")
    hosting_helper = (ROOT / "deploy_firebase_hosting.sh").read_text(encoding="utf-8")
    if 'Path(".firebaserc").write_text' in hosting_helper:
        fail("Firebase deployment helper must not persist a tenant project in .firebaserc")


def verify_security_contract() -> None:
    security = (ROOT / "app/security.py").read_text(encoding="utf-8")
    auth = (ROOT / "app/auth.py").read_text(encoding="utf-8")
    routes = (ROOT / "app/platform_routes.py").read_text(encoding="utf-8")
    local = (ROOT / "app/storage/local.py").read_text(encoding="utf-8")
    firestore = (ROOT / "app/storage/firestore.py").read_text(encoding="utf-8")
    email = (ROOT / "app/services/email_service.py").read_text(encoding="utf-8")
    config = (ROOT / "app/config.py").read_text(encoding="utf-8")

    requirements = {
        "canonical signed-token validation": "is_canonical_urlsafe_token" in security and "is_canonical_urlsafe_token(token)" in auth,
        "Firebase-safe session cookie": 'session_cookie_name: str = "__session"' in config,
        "fragment account links": '/#{parameter}=' in routes,
        "atomic local token claim": "def claim_auth_token" in local and "consumed_at IS NULL" in local,
        "atomic Firestore token claim": "@firestore.transactional" in firestore,
        "reset-link invalidation": "consume_user_auth_tokens" in routes,
        "session revocation after reset": "revoke_user_sessions" in routes,
        "SMTP failure recording": 'outbox["status"] = "failed"' in email,
        "production console-email disablement": "console mode is disabled for production" in email,
    }
    failed = [name for name, okay in requirements.items() if not okay]
    if failed:
        fail("security contract missing: " + ", ".join(failed))


def scan_for_secrets_and_tenant_leaks() -> None:
    api_key = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")
    forbidden_names = {".env", "service-account.json", "credentials.json"}
    forbidden_project = "project-" + "06f060f4-d0cf-40be-a67"
    skip_parts = {".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".git"}
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in skip_parts for part in path.parts):
            continue
        relative = path.relative_to(ROOT)
        if path.name in forbidden_names:
            fail(f"sensitive local file included: {relative}")
        if path.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".pyc", ".zip"}:
            fail(f"generated or private runtime file included: {relative}")
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pptx"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if api_key.search(text):
            fail(f"possible real API key found in {relative}")
        if forbidden_project in text:
            fail(f"tenant-specific project ID remains in {relative}")


def main() -> None:
    require_files()
    verify_version()
    verify_python_javascript_and_shell()
    verify_frontend_and_presentation()
    verify_catalog_files()
    verify_deployment_contract()
    verify_security_contract()
    scan_for_secrets_and_tenant_leaks()
    print("Package verification passed for WorkWise-X 3.0.4 public release.")


if __name__ == "__main__":
    main()
