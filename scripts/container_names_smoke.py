"""Browser regression for container-name presentation and filtering using isolated API fixtures."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright, expect


async def main():
    stamp = datetime.now(timezone.utc).isoformat()
    server = {
        "id": "fixture",
        "name": "Test server",
        "host": "fixture.invalid",
        "tags": [],
        "state": "connected",
        "stale": False,
        "last_seen": stamp,
        "enabled": True,
    }
    rows = [
        {
            "id": name,
            "server_id": "fixture",
            "container_id": f"{index:064x}",
            "container_name": name,
            "at": stamp,
            "level": "info",
            "message": f"{name} ready",
        }
        for index, name in enumerate(["api", "api-worker", "database"], start=1)
    ]
    event = {
        "id": 1,
        "server_id": "fixture",
        "kind": "docker.event",
        "at": stamp,
        "data": {"container_id": rows[0]["container_id"], "container_name": "api", "action": "restart"},
    }
    requests = []

    async def fixture(route):
        url = urlparse(route.request.url)
        body = []
        if url.path == "/api/auth/me":
            body = {
                "user": {"id": "viewer", "username": "viewer", "role": "viewer", "sensitive": True},
                "csrf": "fixture",
            }
        elif url.path == "/api/servers":
            body = [server]
        elif url.path == "/api/events":
            body = [event]
        elif url.path == "/api/logs":
            params = parse_qs(url.query)
            requests.append(params)
            items = rows
            if "container_prefix" in params:
                items = [
                    row
                    for row in items
                    if row["container_name"].lower().startswith(params["container_prefix"][0].lower())
                ]
            if "container_name" in params:
                items = [
                    row
                    for row in items
                    if row["container_name"].lower() == params["container_name"][0].lower()
                ]
            body = {"items": items, "next": None}
        await route.fulfill(json=body)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.route("**/api/**", fixture)
        await page.route_web_socket(
            "**/api/ws*", lambda ws: ws.send(json.dumps({"type": "resync", "cursor": 1}))
        )
        await page.goto("http://localhost:8080")
        await expect(page.locator(".activity strong")).to_have_text("api · docker · event")
        await page.locator("nav button").filter(has_text="Logs").click()
        await expect(page.locator(".log-source strong")).to_have_text(["api", "api-worker", "database"])
        await expect(page.locator(".log-source small").first).to_contain_text("000000000000")
        await page.get_by_label("Container name filter", exact=True).fill("API")
        await expect(page.locator(".log-source strong")).to_have_text(["api", "api-worker"])
        assert requests[-1].get("container_prefix") == ["API"]
        await page.get_by_label("Container name match", exact=True).select_option("exact")
        await expect(page.locator(".log-source strong")).to_have_text(["api"])
        assert requests[-1].get("container_name") == ["API"]
        assert "container_prefix" not in requests[-1]
        await page.get_by_role("button", name="Clear container filter").click()
        await expect(page.locator(".log-source strong")).to_have_count(3)
        artifacts = Path(__file__).resolve().parents[1] / "artifacts"
        artifacts.mkdir(exist_ok=True)
        await page.screenshot(path=str(artifacts / "logs-container-names.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(page.locator(".log-source strong").first).to_be_visible()
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        await browser.close()
        print(
            "Container names browser check passed: activity, names + IDs, prefix/exact/clear filters, mobile"
        )


if __name__ == "__main__":
    asyncio.run(main())
