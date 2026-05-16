from __future__ import annotations

"""Credly badges scraper.

Prefers Credly's public JSON endpoint
``https://www.credly.com/users/<id>/badges.json`` when accessible and
falls back to DOM scraping of the public badges page when the JSON
endpoint returns non-2xx or unexpected payload.

The returned badge dicts mirror the ``certificates`` table columns
(PRD §5.3 lines 279-291): ``name``, ``issuer`` (issuing_organization),
``issue_date``, ``credly_badge_id``, ``badge_image_url``, plus
``source='credly'`` and the original Credly badge URL.
"""

import asyncio
import json
import re

from playwright.async_api import BrowserContext

from packages.common.logging import get_logger
from packages.scrapers.base import polite_sleep_ms

log = get_logger(__name__)


class CredlyScraper:
    site_code = "credly"

    async def fetch_badges(self, ctx: BrowserContext, user_url: str) -> list[dict]:
        """Return badges for the Credly user identified by ``user_url``.

        ``user_url`` may be the full profile URL (e.g.
        ``https://www.credly.com/users/some-user``) or just the user id
        slug. The scraper first tries the JSON endpoint; if that fails
        it falls back to DOM scraping of the public badges page.
        """
        user_id = self._extract_user_id(user_url)
        if not user_id:
            log.warning("credly.fetch_badges: could not parse user_id from %s", user_url)
            return []

        badges = await self._try_json_endpoint(ctx, user_id)
        if badges:
            return badges
        return await self._scrape_dom(ctx, user_id)

    # ----------------------------------------------------------------- helpers

    @staticmethod
    def _extract_user_id(user_url: str) -> str | None:
        if not user_url:
            return None
        if "/" not in user_url and "credly.com" not in user_url:
            return user_url.strip()
        m = re.search(r"credly\.com/users/([^/?#]+)", user_url)
        return m.group(1) if m else None

    async def _try_json_endpoint(self, ctx: BrowserContext, user_id: str) -> list[dict]:
        api_url = f"https://www.credly.com/users/{user_id}/badges.json"
        try:
            req = ctx.request
            resp = await req.get(api_url, timeout=15000)
            if resp.status != 200:
                log.info("credly json endpoint non-200 status=%s user=%s", resp.status, user_id)
                return []
            text = await resp.text()
            data = json.loads(text)
            raw = data.get("data") if isinstance(data, dict) else data
            if not isinstance(raw, list):
                return []
            out: list[dict] = []
            for item in raw:
                try:
                    out.append(self._normalize_json_badge(item))
                except Exception as e:
                    log.warning("credly badge normalize skipped: %s", e)
                    continue
            return out
        except Exception as e:
            log.warning("credly json endpoint failed user=%s err=%s", user_id, e)
            return []

    @staticmethod
    def _normalize_json_badge(item: dict) -> dict:
        # Credly's payload shape varies; cover the common keys.
        template = item.get("badge_template") or item.get("template") or {}
        issuer = template.get("issuer") or item.get("issuer") or {}
        issuer_name = (
            issuer.get("name")
            if isinstance(issuer, dict)
            else (issuer or template.get("issuer_name") or "")
        )
        image = (
            template.get("image_url")
            or template.get("image")
            or item.get("image_url")
            or ""
        )
        return {
            "name": template.get("name") or item.get("name") or "",
            "issuing_organization": issuer_name or "",
            "issue_date": item.get("issued_at") or item.get("issued_at_date"),
            "credly_badge_id": item.get("id") or template.get("id"),
            "badge_image_url": image,
            "credential_url": item.get("public_url") or item.get("url"),
            "source": "credly",
        }

    async def _scrape_dom(self, ctx: BrowserContext, user_id: str) -> list[dict]:
        page_url = f"https://www.credly.com/users/{user_id}/badges"
        page = await ctx.new_page()
        results: list[dict] = []
        try:
            await page.goto(page_url, wait_until="domcontentloaded")
            await asyncio.sleep(polite_sleep_ms())
            # Gentle scroll to trigger lazy-load.
            for _ in range(4):
                await page.mouse.wheel(0, 1200)
                await asyncio.sleep(polite_sleep_ms())

            cards = page.locator(
                "[data-testid='badge-card'], "
                "div.cr-public-earned-badge-grid__badge, "
                "li.badge"
            )
            n = await cards.count()
            for i in range(n):
                try:
                    card = cards.nth(i)
                    name = (
                        await self._safe_inner(
                            card, ["[data-testid='badge-name']", "h3", ".badge-name"]
                        )
                    ) or ""
                    issuer = (
                        await self._safe_inner(
                            card,
                            ["[data-testid='issuer-name']", ".issuer", ".badge-issuer"],
                        )
                    ) or ""
                    href = None
                    try:
                        link = card.locator("a").first
                        href = await link.get_attribute("href")
                    except Exception:
                        pass
                    if href and not href.startswith("http"):
                        href = "https://www.credly.com" + href

                    img = None
                    try:
                        img_loc = card.locator("img").first
                        if await img_loc.count() > 0:
                            img = await img_loc.get_attribute("src")
                    except Exception:
                        pass

                    badge_id = None
                    if href:
                        m = re.search(r"/badges/([0-9a-f-]+)", href)
                        if m:
                            badge_id = m.group(1)

                    results.append(
                        {
                            "name": name.strip(),
                            "issuing_organization": issuer.strip(),
                            "issue_date": None,
                            "credly_badge_id": badge_id,
                            "badge_image_url": img,
                            "credential_url": href,
                            "source": "credly",
                        }
                    )
                except Exception as e:
                    log.warning("credly DOM badge #%d skipped: %s", i, e)
                    continue
        except Exception as e:
            log.warning("credly DOM scrape failed user=%s err=%s", user_id, e)
        finally:
            await page.close()
        return results

    async def _safe_inner(self, loc_or_page, selectors: list[str]) -> str | None:
        for sel in selectors:
            try:
                sub = loc_or_page.locator(sel).first
                if await sub.count() > 0:
                    txt = (await sub.inner_text(timeout=2500)).strip()
                    if txt:
                        return txt
            except Exception:
                continue
        return None
