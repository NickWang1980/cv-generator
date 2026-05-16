from __future__ import annotations

"""LinkedIn profile scraper.

Scrapes a public LinkedIn profile page (``linkedin.com/in/<slug>``) and
returns a dict shaped like the ``profiles`` row plus child collections
(experiences, educations, skills, certificates) defined in PRD §5.3
(lines 213-336).

Compliance & etiquette
----------------------
* Respect LinkedIn ToS and the user's own data ownership boundary
  (PRD §F2.3 #6). This scraper assumes the caller is fetching their
  OWN profile or one they have explicit consent to access.
* The :class:`BrowserContext` MUST already carry valid auth cookies —
  this scraper does NOT perform login.
* Polite-sleep delays (``await polite_sleep_ms()``) are inserted
  between every navigation / scroll step. Rate limit must stay below
  the per-site ``rate_limit_per_min`` value configured by the caller
  (PRD §F3, §11 RPA).
* Selectors are best-effort and WILL drift when LinkedIn updates its
  DOM (see PRD §15 risk register). Prefer ``[data-test-id=...]``,
  fall back to text-pattern matching.
"""

import asyncio
import re

from playwright.async_api import BrowserContext, TimeoutError as PWTimeoutError

from packages.common.logging import get_logger
from packages.scrapers.base import polite_sleep_ms

log = get_logger(__name__)


class LinkedInProfileScraper:
    """Scrape a single LinkedIn profile page into a profile-shaped dict."""

    site_code = "linkedin_profile"
    PROFILE_BASE = "https://www.linkedin.com/in/"

    async def scrape(self, ctx: BrowserContext, profile_url: str) -> dict:
        """Open ``profile_url`` and return a dict mirroring ``profiles`` +
        children (experiences/educations/skills/certificates).

        Returns a partial structure even on individual section failure;
        sections that error out are logged and left empty.
        """
        if not profile_url.startswith("http"):
            profile_url = self.PROFILE_BASE + profile_url.lstrip("/")

        page = await ctx.new_page()
        result: dict = {
            "linkedin_url": profile_url,
            "headline": None,
            "location": None,
            "summary": None,
            "experiences": [],
            "educations": [],
            "skills": [],
            "certificates": [],
        }

        try:
            await page.goto(profile_url, wait_until="domcontentloaded")
            await asyncio.sleep(polite_sleep_ms())
            # Gentle scroll to trigger lazy-loaded sections.
            for _ in range(6):
                await page.mouse.wheel(0, 1200)
                await asyncio.sleep(polite_sleep_ms())

            result["headline"] = await self._safe_text(
                page,
                [
                    "[data-test-id='profile-headline']",
                    "div.text-body-medium.break-words",
                    "h2.top-card-layout__headline",
                ],
            )
            result["location"] = await self._safe_text(
                page,
                [
                    "[data-test-id='profile-location']",
                    "span.text-body-small.inline.t-black--light.break-words",
                    "div.top-card__subline-item",
                ],
            )
            result["summary"] = await self._safe_text(
                page,
                [
                    "section[data-section='summary'] div.display-flex span[aria-hidden='true']",
                    "section.summary div.inline-show-more-text",
                    "section#about ~ div span[aria-hidden='true']",
                ],
            )

            result["experiences"] = await self._scrape_experiences(page)
            result["educations"] = await self._scrape_educations(page)
            result["skills"] = await self._scrape_skills(page)
            result["certificates"] = await self._scrape_certificates(page)
        except Exception as e:  # pragma: no cover - best-effort
            log.exception("linkedin_profile.scrape failed url=%s err=%s", profile_url, e)
        finally:
            await page.close()

        return result

    # ------------------------------------------------------------------ utils

    async def _safe_text(self, page, selectors: list[str]) -> str | None:
        """Return inner_text for the first matching selector, else None."""
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if await loc.count() > 0:
                    txt = (await loc.inner_text(timeout=2500)).strip()
                    if txt:
                        return txt
            except PWTimeoutError:
                continue
            except Exception as e:
                log.debug("safe_text selector=%s err=%s", sel, e)
                continue
        return None

    async def _scrape_experiences(self, page) -> list[dict]:
        items: list[dict] = []
        try:
            cards = page.locator(
                "section#experience ~ div li.artdeco-list__item, "
                "section[data-section='experience'] li"
            )
            n = await cards.count()
            for i in range(n):
                try:
                    card = cards.nth(i)
                    title = (await self._first_text(card, ["span[aria-hidden='true']", "h3"])) or ""
                    company = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal span[aria-hidden='true']",
                                "p.pv-entity__secondary-title",
                            ],
                        )
                    ) or ""
                    date_text = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal.t-black--light span[aria-hidden='true']",
                                "h4.pv-entity__date-range span:nth-child(2)",
                            ],
                        )
                    ) or ""
                    start_date, end_date, is_current = self._parse_date_range(date_text)
                    description = (
                        await self._first_text(
                            card,
                            [
                                "div.inline-show-more-text span[aria-hidden='true']",
                                "div.pv-entity__description",
                            ],
                        )
                    ) or ""
                    items.append(
                        {
                            "title": title,
                            "company": company,
                            "start_date": start_date,
                            "end_date": end_date,
                            "is_current": int(is_current),
                            "description": description,
                            "display_order": i,
                        }
                    )
                    await asyncio.sleep(polite_sleep_ms())
                except Exception as e:
                    log.warning("experience #%d skipped: %s", i, e)
                    continue
        except Exception as e:
            log.warning("experiences section failed: %s", e)
        return items

    async def _scrape_educations(self, page) -> list[dict]:
        items: list[dict] = []
        try:
            cards = page.locator(
                "section#education ~ div li.artdeco-list__item, "
                "section[data-section='education'] li"
            )
            n = await cards.count()
            for i in range(n):
                try:
                    card = cards.nth(i)
                    school = (await self._first_text(card, ["span[aria-hidden='true']", "h3"])) or ""
                    degree = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal span[aria-hidden='true']",
                                "p.pv-entity__degree-name span.pv-entity__comma-item",
                            ],
                        )
                    ) or ""
                    field = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal:nth-of-type(2) span[aria-hidden='true']",
                                "p.pv-entity__fos span.pv-entity__comma-item",
                            ],
                        )
                    ) or ""
                    date_text = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal.t-black--light span[aria-hidden='true']",
                                "p.pv-entity__dates span:nth-child(2)",
                            ],
                        )
                    ) or ""
                    start_date, end_date, _ = self._parse_date_range(date_text)
                    items.append(
                        {
                            "school": school,
                            "degree": degree,
                            "field_of_study": field,
                            "start_date": start_date,
                            "end_date": end_date,
                            "display_order": i,
                        }
                    )
                    await asyncio.sleep(polite_sleep_ms())
                except Exception as e:
                    log.warning("education #%d skipped: %s", i, e)
                    continue
        except Exception as e:
            log.warning("educations section failed: %s", e)
        return items

    async def _scrape_skills(self, page) -> list[dict]:
        items: list[dict] = []
        try:
            cards = page.locator(
                "section#skills ~ div li.artdeco-list__item, "
                "section[data-section='skills'] li"
            )
            n = await cards.count()
            for i in range(n):
                try:
                    card = cards.nth(i)
                    name = (
                        await self._first_text(
                            card,
                            [
                                "span[aria-hidden='true']",
                                "div.pv-skill-category-entity__name span",
                            ],
                        )
                    ) or ""
                    if not name:
                        continue
                    items.append(
                        {
                            "name": name,
                            "display_order": i,
                            "is_top_skill": int(i < 3),
                        }
                    )
                except Exception as e:
                    log.warning("skill #%d skipped: %s", i, e)
                    continue
        except Exception as e:
            log.warning("skills section failed: %s", e)
        return items

    async def _scrape_certificates(self, page) -> list[dict]:
        items: list[dict] = []
        try:
            cards = page.locator(
                "section#licenses_and_certifications ~ div li.artdeco-list__item, "
                "section[data-section='certifications'] li"
            )
            n = await cards.count()
            for i in range(n):
                try:
                    card = cards.nth(i)
                    name = (await self._first_text(card, ["span[aria-hidden='true']", "h3"])) or ""
                    issuer = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal span[aria-hidden='true']",
                                "p.pv-entity__secondary-title",
                            ],
                        )
                    ) or ""
                    date_text = (
                        await self._first_text(
                            card,
                            [
                                "span.t-14.t-normal.t-black--light span[aria-hidden='true']",
                                "p.pv-entity__dates",
                            ],
                        )
                    ) or ""
                    issue_date, expiration_date, _ = self._parse_date_range(date_text)
                    cred_url = None
                    try:
                        link = card.locator("a[href*='credly.com'], a[href*='credential']").first
                        if await link.count() > 0:
                            cred_url = await link.get_attribute("href")
                    except Exception:
                        pass
                    items.append(
                        {
                            "name": name,
                            "issuing_organization": issuer,
                            "issue_date": issue_date,
                            "expiration_date": expiration_date,
                            "credential_url": cred_url,
                            "source": "linkedin",
                        }
                    )
                    await asyncio.sleep(polite_sleep_ms())
                except Exception as e:
                    log.warning("certificate #%d skipped: %s", i, e)
                    continue
        except Exception as e:
            log.warning("certificates section failed: %s", e)
        return items

    async def _first_text(self, locator, selectors: list[str]) -> str | None:
        for sel in selectors:
            try:
                sub = locator.locator(sel).first
                if await sub.count() > 0:
                    txt = (await sub.inner_text(timeout=2000)).strip()
                    if txt:
                        return txt
            except Exception:
                continue
        return None

    @staticmethod
    def _parse_date_range(text: str) -> tuple[str | None, str | None, bool]:
        """Parse a LinkedIn date-range string into (start, end, is_current).

        Accepts patterns like "Jan 2020 - Present · 4 yrs",
        "2018 - 2021", "May 2022 - Jul 2023". Returns raw substrings
        with no normalization (callers may further parse).
        """
        if not text:
            return None, None, False
        cleaned = text.split("·")[0].strip()
        parts = re.split(r"\s*[-–—]\s*", cleaned, maxsplit=1)
        if len(parts) == 1:
            return parts[0].strip() or None, None, False
        start = parts[0].strip() or None
        end_raw = parts[1].strip()
        is_current = bool(re.search(r"present|current|now", end_raw, re.I))
        end = None if is_current else (end_raw or None)
        return start, end, is_current
