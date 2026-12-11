"""Exercise Compose UI against mocked API data; never connect to real servers.

Run against a frontend dev/preview server:
  TW_UI_URL=http://127.0.0.1:5177 backend/.venv/bin/python scripts/compose_browser_smoke.py
"""

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect


async def main():
    stamp = datetime.now(timezone.utc).isoformat()
    user = {"id": "admin", "username": "admin", "role": "admin", "sensitive": True, "active": True}
    servers = [
        {
            "id": key,
            "name": name,
            "host": "fixture",
            "port": 22,
            "username": "monitor",
            "state": "connected",
            "detail": "",
            "tags": [],
            "enabled": True,
            "stale": False,
            "last_seen": stamp,
            "docker_enabled": True,
        }
        for key, name in [("one", "Production"), ("two", "Staging")]
    ]

    def resource(identifier, server="one", project="store", service="web", state="running", stale=False):
        data = {
            "image": "fixture:latest",
            "cpu_percent": 2.5,
            "memory_bytes": 1024 * 1024,
            "memory_percent": 10,
            "restart_count": 0,
            "health": "none",
        }
        if project:
            data["compose"] = {
                "project": project,
                "service": service,
                "working_dir": "/srv/store",
                "config_files": ["/srv/store/compose.yaml", "/srv/store/override.yaml"],
                "version": "2.39.0",
                "config_hash": "fixture-hash",
                "container_number": "1",
                "oneoff": False,
            }
        return {
            "id": identifier,
            "server_id": server,
            "provider": "docker",
            "external_id": identifier,
            "name": identifier,
            "kind": "container",
            "state": state,
            "data": data,
            "collected_at": stamp,
            "stale": stale,
        }

    resources = [
        resource("custom-web"),
        resource("store-worker", service="worker", state="exited"),
        resource("staging-web", server="two", stale=True),
        resource("standalone", project=None),
        resource("removed", state="removed"),
    ]
    requests = []
    fail_config = False

    async def route_api(route):
        path = urlparse(route.request.url).path
        status = 200
        if path == "/api/auth/me":
            body = {"user": user, "csrf": "fixture"}
        elif path == "/api/servers":
            body = servers
        elif path == "/api/resources":
            body = resources
        elif path.endswith("/compose-config"):
            requests.append(route.request.url)
            if fail_config:
                status, body = (
                    502,
                    {
                        "detail": "Compose files are unavailable. Check SSH connectivity, SFTP support, and file permissions."
                    },
                )
            else:
                body = {
                    "files": [
                        {
                            "path": "/srv/store/compose.yaml",
                            "content": "services:\n  web:\n    image: fixture:latest\n",
                            "error": None,
                        },
                        {
                            "path": "/srv/store/override.yaml",
                            "content": None,
                            "error": "File not found on the monitored server.",
                        },
                    ],
                    "notice": None,
                }
        else:
            body = []
        await route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    artifacts = Path(__file__).resolve().parents[1] / "artifacts"
    artifacts.mkdir(exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 1050})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.route("**/api/**", route_api)
        await page.route_web_socket(
            "**/api/ws*", lambda socket: socket.send(json.dumps({"type": "resync", "cursor": 1}))
        )
        await page.goto(os.environ.get("TW_UI_URL", "http://127.0.0.1:5177"))
        await page.locator("nav button").filter(has_text="Docker").click()
        await expect(page.locator(".compose-project")).to_have_count(2)
        await page.get_by_label("Filter server", exact=True).select_option("two")
        await expect(page.locator(".compose-project")).to_have_count(1)
        await expect(page.locator(".compose-project").get_by_text("Staging", exact=False)).to_be_visible()
        await page.get_by_label("Filter server", exact=True).select_option("")
        await expect(page.locator(".compose-project")).to_have_count(2)
        await expect(page.get_by_text("Standalone containers", exact=False)).to_be_visible()
        production = page.locator(".compose-project").filter(has_text="Production")
        await expect(production.get_by_text("2 services · 2 containers", exact=False)).to_be_visible()
        await expect(production.get_by_text("partial", exact=True)).to_be_visible()
        await page.get_by_role("button", name="Expand store on Production", exact=True).click()
        await expect(production.get_by_role("button", name="custom-web", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="removed", exact=True)).to_have_count(0)
        await page.get_by_role("textbox", name="Find a Compose project").fill("Staging")
        await expect(page.locator(".compose-project")).to_have_count(1)
        await page.get_by_role("textbox", name="Find a Compose project").fill("worker")
        await expect(page.locator(".compose-project")).to_have_count(1)
        await page.get_by_role("textbox", name="Find a Compose project").fill("")
        await production.get_by_role("button", name="Project info").click()
        dialog = page.get_by_role("dialog")
        await expect(dialog.get_by_text("Compose project: store", exact=True)).to_be_visible()
        await dialog.get_by_role("button", name="Load Compose files").click()
        await expect(dialog.locator("pre")).to_contain_text("image: fixture:latest")
        await expect(dialog.get_by_text("File not found on the monitored server.")).to_be_visible()
        assert requests[-1].endswith("project=true")
        await page.screenshot(
            path=str(artifacts / "compose-project-dark.png"), full_page=True, animations="disabled"
        )
        await dialog.get_by_role("button", name="custom-web", exact=True).click()
        await expect(dialog.get_by_text("Configuration hash", exact=True)).to_be_visible()
        await dialog.get_by_role("button", name="Load Compose files").click()
        await expect(dialog.locator("pre")).to_contain_text("services:")
        assert requests[-1].endswith("project=false")
        fail_config = True
        await dialog.get_by_role("button", name="Reload Compose files").click()
        await expect(dialog.get_by_text("Compose files are unavailable.", exact=False)).to_be_visible()
        await dialog.locator(".bp6-dialog-close-button").click()
        await expect(dialog).to_have_count(0)
        await page.get_by_role("button", name="Toggle theme").click()
        await page.screenshot(
            path=str(artifacts / "compose-projects-light.png"), full_page=True, animations="disabled"
        )
        await page.get_by_role("button", name="All containers", exact=True).click()
        await expect(page.get_by_role("button", name="standalone", exact=True)).to_be_visible()
        await page.get_by_role("button", name="Compose projects", exact=True).click()
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.screenshot(
            path=str(artifacts / "compose-projects-mobile.png"), full_page=True, animations="disabled"
        )
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await production.get_by_role("button", name="Project info").click()
        await expect(page.get_by_role("button", name="Load Compose files")).to_be_visible()
        await page.screenshot(
            path=str(artifacts / "compose-project-mobile.png"), full_page=True, animations="disabled"
        )
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await dialog.locator(".bp6-dialog-close-button").click()
        await expect(dialog).to_have_count(0)
        user.update(role="viewer", sensitive=False)
        fail_config = False
        await page.reload()
        await page.locator("nav button").filter(has_text="Docker").click()
        await production.get_by_role("button", name="Project info").click()
        await expect(
            dialog.get_by_text("Sensitive data access is required to read Compose files.")
        ).to_be_visible()
        await expect(dialog.get_by_role("button", name="Load Compose files")).to_have_count(0)
        assert not errors, errors
        await browser.close()
        print(
            "Compose UI passed: grouping, search, project/container configs, unavailable files, permissions, themes, mobile."
        )


if __name__ == "__main__":
    asyncio.run(main())
