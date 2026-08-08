#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Browser smoke skipped: playwright is not installed.")
        return

    with tempfile.TemporaryDirectory(prefix="ai-advantage-browser-") as temp_dir:
        settings = Settings(
            environment="test",
            storage_backend="local",
            local_db_path=str(Path(temp_dir) / "browser.sqlite3"),
            session_secret="browser-smoke-session-secret-" * 3,
            ai_enabled=False,
            realtime_enabled=False,
            email_delivery_mode="console",
            _env_file=None,
        )
        with TestClient(create_app(settings)) as client:
            fixtures: dict[str, tuple[int, str, str]] = {}
            for path in (
                "/api/session",
                "/api/catalog",
                "/api/platform",
                "/api/labs",
                "/api/consultants",
                "/api/intelligence",
            ):
                response = client.get(path)
                if response.status_code != 200:
                    raise RuntimeError(f"fixture endpoint failed: {path} {response.status_code}")
                fixtures[path] = (200, response.text, "application/json")

        index = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "app" / "static" / "css" / "styles.css").read_text(encoding="utf-8")
        app_js = (ROOT / "app" / "static" / "js" / "app.js").read_text(encoding="utf-8")
        platform_js = (ROOT / "app" / "static" / "js" / "platform.js").read_text(encoding="utf-8")
        fixture_payloads = {path: json.loads(body) for path, (_, body, _) in fixtures.items()}
        fetch_prelude = f"""
<script>
window.__SMOKE_FIXTURES__ = {json.dumps(fixture_payloads)};
window.fetch = async function(input) {{
  const raw = typeof input === 'string' ? input : input.url;
  const url = new URL(raw, 'https://app.test');
  const payload = window.__SMOKE_FIXTURES__[url.pathname];
  if (payload === undefined) {{
    return new Response(JSON.stringify({{detail: `Unmocked browser smoke path: ${{url.pathname}}`}}),
      {{status: 404, headers: {{'Content-Type': 'application/json'}}}});
  }}
  return new Response(JSON.stringify(payload),
    {{status: 200, headers: {{'Content-Type': 'application/json'}}}});
}};
</script>
"""
        standalone = index.replace(
            '<link rel="stylesheet" href="/static/css/styles.css">',
            f'<style>{css}</style>',
        )
        standalone = standalone.replace(
            '<script src="/static/js/app.js" defer></script>',
            fetch_prelude + f'<script>{app_js}</script>',
        )
        standalone = standalone.replace(
            '<script src="/static/js/platform.js" defer></script>',
            f'<script>{platform_js}</script>',
        )

        with sync_playwright() as playwright:
            executable = "/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None
            browser = playwright.chromium.launch(
                headless=True,
                executable_path=executable,
                args=["--no-sandbox"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(f"pageerror: {error}"))
            page.on(
                "console",
                lambda message: errors.append(f"console error: {message.text}")
                if message.type == "error"
                else None,
            )

            page.set_content(standalone, wait_until="networkidle")
            assert page.title().startswith("WorkWise-X")
            assert page.locator(".app-view.active").get_attribute("data-view") == "home"
            assert page.locator('a[href="/presentation.pdf"]').count() >= 2

            page.evaluate("showView('privacy')")
            assert page.locator(".app-view.active").get_attribute("data-view") == "privacy"
            page.evaluate("showView('terms')")
            assert page.locator(".app-view.active").get_attribute("data-view") == "terms"

            page.locator('[data-view-target="platform"]').first.click()
            page.locator("#platform-stat-grid .metric-card").first.wait_for()
            assert page.locator(".platform-module-card").count() == 6
            assert page.locator("#platform-stat-grid .metric-card").count() >= 4

            expected_counts = {
                "labs": 17,
                "consultants": 3,
                "intelligence": 8,
            }
            selectors = {
                "labs": "#lab-grid .lab-card",
                "consultants": "#consultant-grid .consultant-card",
                "intelligence": "#intelligence-grid .intelligence-card",
            }
            for view, minimum in expected_counts.items():
                page.evaluate("view => showView(view)", view)
                page.locator(selectors[view]).first.wait_for()
                assert page.locator(".app-view.active").get_attribute("data-view") == view
                assert page.locator(selectors[view]).count() >= minimum

            page.set_viewport_size({"width": 390, "height": 844})
            page.evaluate("showView('platform')")
            page.wait_for_timeout(100)
            overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            assert overflow <= 2, f"mobile horizontal overflow: {overflow}px"

            page.locator("#mobile-nav-toggle").click()
            assert page.locator("#mobile-nav-toggle").get_attribute("aria-expanded") == "true"
            assert "open" in (page.locator("#primary-nav").get_attribute("class") or "")
            page.locator('#primary-nav [data-view-target="home"]').click()
            assert page.locator(".app-view.active").get_attribute("data-view") == "home"
            assert page.locator("#mobile-nav-toggle").get_attribute("aria-expanded") == "false"

            page.locator("#auth-open-button").click()
            assert "hidden" not in (page.locator("#auth-modal").get_attribute("class") or "")
            page.locator("#auth-close-button").click()
            assert "hidden" in (page.locator("#auth-modal").get_attribute("class") or "")

            browser.close()
            if errors:
                raise RuntimeError("; ".join(errors))

    print("Browser smoke passed: WorkWise-X home, presentation links, legal views, platform modules and mobile layout.")


if __name__ == "__main__":
    main()
