"""Diagnostic: run LinkedInProfileScraper against a single profile URL in a
HEADED Chromium and print exactly what each section returns.

Goal: isolate bug #1 from the import flow (the LinkedIn scraper returning all
sections empty) without touching the DB, the worker, or .env.

Usage
-----
    python -m scripts.diag_linkedin_scrape
    python -m scripts.diag_linkedin_scrape https://www.linkedin.com/in/<slug>

Behavior
--------
* Loads a previously-saved Playwright storage_state from
  ``data/diag/li_state.json`` if one exists, so you don't have to re-login on
  every run.
* Launches HEADED Chromium so you can see what the scraper sees.
* If no ``li_at`` cookie is present, opens ``linkedin.com/login`` and waits
  for you to complete sign-in (up to 10 min). Saves storage_state afterwards.
* Runs ``LinkedInProfileScraper().scrape(ctx, url)``.
* Re-navigates to the URL in a separate page and dumps the rendered HTML to
  ``logs/diag-linkedin-<UTC-ts>.html`` so selectors can be iterated offline.
* Prints per-section character count / item count and a sample of items.
* Returns exit code 2 if any section is empty (so you can spot it in a loop).

Side-effects
------------
Writes only inside the repo (``data/diag/``, ``logs/``). Never writes to the
application DB.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import async_playwright

from packages.scrapers.linkedin_profile import LinkedInProfileScraper

REPO = Path(__file__).resolve().parents[1]
STATE_PATH = REPO / "data" / "diag" / "li_state.json"
LOGS_DIR = REPO / "logs"

DEFAULT_URL = "https://www.linkedin.com/in/nicholas-wang-ying"


def _load_state() -> dict | None:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"[diag] failed to load saved state: {exc}")
    return None


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    print(f"[diag] storage_state saved -> {STATE_PATH}")


async def _has_li_at(ctx) -> bool:
    cookies = await ctx.cookies("https://www.linkedin.com")
    return any(c.get("name") == "li_at" and c.get("value") for c in cookies)


async def _ensure_logged_in(ctx, page, timeout_s: int = 600) -> None:
    if await _has_li_at(ctx):
        print("[diag] existing li_at cookie detected — skipping login.")
        return
    print("[diag] no LinkedIn session — opening login page.")
    print(f"[diag] complete login in the headed window within {timeout_s}s.")
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    deadline = asyncio.get_event_loop().time() + timeout_s
    while asyncio.get_event_loop().time() < deadline:
        if await _has_li_at(ctx):
            print("[diag] login detected (li_at present).")
            return
        await asyncio.sleep(2)
    raise RuntimeError("Login was not completed within the timeout.")


def _fmt_scalar(v) -> tuple[int, str]:
    if v is None:
        return 0, "None"
    if isinstance(v, str):
        n = len(v)
        sample = v if n <= 80 else (v[:80] + "…")
        return n, repr(sample)
    return 1, repr(v)


async def main(url: str) -> int:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    state = _load_state()

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        ctx = await browser.new_context(
            storage_state=state or None,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/127.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 900},
        )

        login_page = await ctx.new_page()
        try:
            await _ensure_logged_in(ctx, login_page)
        finally:
            await login_page.close()

        _save_state(await ctx.storage_state())

        print(f"\n[diag] scraping {url}")
        result = await LinkedInProfileScraper().scrape(ctx, url)

        # Re-navigate in a fresh page to capture rendered HTML and final URL.
        page = await ctx.new_page()
        final_url = None
        try:
            await page.goto(url, wait_until="domcontentloaded")
            for _ in range(6):
                await page.mouse.wheel(0, 1200)
                await asyncio.sleep(1.0)
            final_url = page.url
            html = await page.content()
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            html_path = LOGS_DIR / f"diag-linkedin-{ts}.html"
            html_path.write_text(html, encoding="utf-8")
            print(f"[diag] navigated  -> {url}")
            print(f"[diag] final URL  -> {final_url}")
            print(f"[diag] HTML dump  -> {html_path}")
            if final_url and ("authwall" in final_url or "/login" in final_url):
                print(
                    "[diag] WARNING: LinkedIn redirected to login/authwall — "
                    "cookies likely expired or page requires re-auth."
                )
        finally:
            await page.close()
            await ctx.close()
            await browser.close()

    # ------- Pretty-print scraper result -------
    print("\n=== SCRAPER RESULT ===")
    for k in ("linkedin_url", "headline", "location", "summary"):
        n, sample = _fmt_scalar(result.get(k))
        print(f"  {k:14} chars={n:<5} value={sample}")
    for k in ("experiences", "educations", "skills", "certificates"):
        items = result.get(k) or []
        print(f"  {k:14} count={len(items)}")
        for i, item in enumerate(items[:3]):
            print(f"      [{i}] {json.dumps(item, ensure_ascii=False)[:160]}")
        if len(items) > 3:
            print(f"      ... +{len(items) - 3} more")
    print("=======================")

    empty_keys = []
    for k in ("headline", "location", "summary"):
        if not result.get(k):
            empty_keys.append(k)
    for k in ("experiences", "educations", "skills", "certificates"):
        if not (result.get(k) or []):
            empty_keys.append(k)

    if empty_keys:
        print(f"\n[diag] empty sections: {empty_keys}")
        print(
            "[diag] inspect the dumped HTML and update selectors in "
            "packages/scrapers/linkedin_profile.py"
        )
        return 2
    print("\n[diag] all sections returned data — selectors look healthy.")
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    sys.exit(asyncio.run(main(target)))
