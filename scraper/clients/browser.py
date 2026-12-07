from pathlib import Path
from playwright.sync_api import sync_playwright


class BrowserClient:
    def __init__(self, headless=True, timeout=45000, debug_dir="debug"):
        self.headless = headless
        self.timeout = timeout
        self.debug_dir = Path(debug_dir)

    def get_html(self, url: str, name: str = "page") -> str:
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            page = browser.new_page(
                locale="de-DE",
                viewport={"width": 1440, "height": 1200},
            )
            page.set_default_timeout(self.timeout)
            page.goto(url, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            html = page.content()
            (self.debug_dir / f"{name}.html").write_text(html, encoding="utf-8")
            if not self.headless:
                page.screenshot(path=str(self.debug_dir / f"{name}.png"), full_page=True)
            browser.close()
            return html
