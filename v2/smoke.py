"""Run against a local instance containing E0 2425."""

from playwright.sync_api import sync_playwright
import shutil, os

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=shutil.which("chromium"), args=["--no-sandbox"]
    )
    for width in (390, 1280):
        page = b.new_page(viewport=dict(width=width, height=850))
        page.set_default_timeout(12000)
        page.goto(os.getenv("BASE_URL", "http://127.0.0.1:8070"))
        page.wait_for_selector("#league option", state="attached")
        page.wait_for_selector("nav .active")
        page.fill("#day", "2025-05-25")
        page.click("#filters button:first-of-type")
        page.wait_for_selector(".row")
        assert page.locator(".row").count() == 10
        page.locator(".row").first.click()
        page.wait_for_selector("#detail meter")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.click("[data-page=calc]")
        page.select_option("#picks", ["Local", "1X"])
        page.fill("#price", "2")
        page.fill("#multi", "3")
        page.click("#slip button")
        page.wait_for_selector('#answer:text("Implícita")')
        print(width, page.inner_text("#answer"))
        page.click("[data-page=models]")
        page.wait_for_selector("#performance details")
        page.close()
    b.close()
