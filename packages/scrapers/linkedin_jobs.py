from __future__ import annotations

from packages.scrapers.base import JobScraper, JobListing, SearchInput
from playwright.async_api import BrowserContext
import urllib.parse
import asyncio
import random


class LinkedInJobsScraper:
    site_code = "linkedin"
    SEARCH = "https://www.linkedin.com/jobs/search/?keywords={k}&location={l}"

    async def search(self, ctx: BrowserContext, input_: SearchInput):
        url = self.SEARCH.format(
            k=urllib.parse.quote(input_.keywords),
            l=urllib.parse.quote(input_.location or ""),
        )
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(1.0, 2.5))

        # Selector strategy: prefer stable testid > role+name > class
        cards = page.locator("ul.jobs-search__results-list li, div.job-card-container")
        n = min(await cards.count(), input_.max_results)
        for i in range(n):
            card = cards.nth(i)
            title = await card.locator("h3, [data-test-job-title]").inner_text()
            company = await card.locator("h4, [data-test-job-company]").inner_text()
            href = await card.locator("a").first.get_attribute("href")
            brief = (await card.inner_text())[:280]
            # Open detail page in same context for full JD
            detail_url = href if href and href.startswith("http") else f"https://www.linkedin.com{href}"
            detail = await ctx.new_page()
            await detail.goto(detail_url, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(0.8, 2.5))
            full_jd = await detail.locator("div.show-more-less-html__markup, div.description__text").inner_text()
            await detail.close()
            yield JobListing(
                external_id=None,
                url=detail_url,
                title=title.strip(),
                company=company.strip(),
                location=None,
                posted_at=None,
                salary_text=None,
                brief_jd=brief.strip(),
                full_jd=full_jd.strip(),
            )
        await page.close()
