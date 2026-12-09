"""Exercise the running Compose UI with Playwright. Never prints credentials."""

import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def main():
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 1100})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto("http://localhost:8080")
        await page.get_by_label("Username", exact=True).fill("admin")
        await page.get_by_label("Password", exact=True).fill(
            (ROOT / "secrets/admin_password").read_text().strip()
        )
        await page.get_by_role("button", name="Sign in", exact=True).click()
        await page.get_by_text("Your infrastructure, at a glance.").wait_for()
        await page.get_by_text("Live updates", exact=True).wait_for()
        await page.screenshot(path=str(artifacts / "overview-dark.png"), full_page=True)
        await page.get_by_role("button", name="Toggle theme").click()
        await page.screenshot(path=str(artifacts / "overview-light.png"), full_page=True)
        await page.get_by_role("button", name="Toggle theme").click()
        for name in ("Servers", "Docker", "RabbitMQ", "Logs", "Alerts", "Settings"):
            await page.locator("nav button").filter(has_text=name).click()
            await page.wait_for_timeout(300)
            assert await page.locator(".main-content").is_visible()
            if name == "RabbitMQ":
                await page.get_by_text("Read-only monitoring", exact=True).wait_for()
                assert await page.get_by_role("button", name="Publish", exact=True).count() == 0
                await page.screenshot(path=str(artifacts / "rabbitmq.png"), full_page=True)
        for name in ("Notifications", "Users", "Audit", "Operations", "System", "Rules"):
            await page.locator(".tabs button").filter(has_text=name).click()
            await page.wait_for_timeout(200)
        await page.locator("nav button").filter(has_text="Overview").click()
        await page.get_by_role("button", name="Connect server", exact=True).click()
        await page.get_by_label("Server name", exact=True).fill("validation-preview")
        assert not await page.get_by_role("button", name="Connect server", exact=True).last.is_enabled()
        await page.get_by_role("button", name="Cancel", exact=True).click()
        await page.reload()
        await page.get_by_text("Your infrastructure, at a glance.").wait_for()
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.screenshot(path=str(artifacts / "overview-mobile.png"), full_page=True)
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        await browser.close()
        print(
            "Browser smoke passed: login, WebSocket, all views, themes, onboarding validation, session restore, mobile layout"
        )


if __name__ == "__main__":
    asyncio.run(main())
