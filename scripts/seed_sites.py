"""Seed default site_configs for the system tenant. Tenants can clone or override later."""
import asyncio
import json
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import text
from packages.db.session import SessionLocal


DEFAULTS = [
    {
        "site_code": "linkedin",
        "display_name": "LinkedIn Jobs",
        "base_url": "https://www.linkedin.com/jobs/",
        "search_url_template": "https://www.linkedin.com/jobs/search/?keywords={keywords}&location={location}",
        "scraper_module": "packages.scrapers.linkedin_jobs:LinkedInJobsScraper",
        "config_json": {"requires_login": True, "rate_limit_per_min": 20},
    },
    {
        "site_code": "glassdoor",
        "display_name": "Glassdoor",
        "base_url": "https://www.glassdoor.com/Job/",
        "search_url_template": "https://www.glassdoor.com/Job/jobs.htm?sc.keyword={keywords}&locKeyword={location}",
        "scraper_module": "packages.scrapers.glassdoor:GlassdoorScraper",
        "config_json": {"requires_login": True, "rate_limit_per_min": 20},
    },
    {
        "site_code": "foundit_sg",
        "display_name": "foundit.sg",
        "base_url": "https://www.foundit.sg/",
        "search_url_template": "https://www.foundit.sg/search/{keywords}-jobs-in-{location}",
        "scraper_module": "packages.scrapers.foundit_sg:FounditSGScraper",
        "config_json": {"requires_login": False, "rate_limit_per_min": 30},
    },
    {
        "site_code": "ibm_careers",
        "display_name": "IBM Careers",
        "base_url": "https://careers.ibm.com/",
        "search_url_template": "https://careers.ibm.com/search-jobs?keywords={keywords}&location={location}",
        "scraper_module": "packages.scrapers.ibm_careers:IBMCareersScraper",
        "config_json": {"requires_login": False, "rate_limit_per_min": 30},
    },
]


async def main():
    async with SessionLocal() as db:
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        tenant_id = r.scalar_one()
        now = datetime.now(UTC).isoformat()
        for s in DEFAULTS:
            await db.execute(text("""
                INSERT OR IGNORE INTO site_configs
                  (id, tenant_id, site_code, display_name, base_url,
                   search_url_template, is_enabled, scraper_module,
                   config_json, rate_limit_per_min, created_at, updated_at)
                VALUES
                  (:id, :t, :sc, :dn, :b, :st, 1, :sm, :cfg, :rl, :n, :n)
            """), {
                "id": str(ULID()), "t": tenant_id,
                "sc": s["site_code"], "dn": s["display_name"], "b": s["base_url"],
                "st": s["search_url_template"], "sm": s["scraper_module"],
                "cfg": json.dumps(s["config_json"]),
                "rl": s["config_json"]["rate_limit_per_min"],
                "n": now,
            })
        await db.commit()
        print(f"[seed] Inserted {len(DEFAULTS)} default site_configs.")


if __name__ == "__main__":
    asyncio.run(main())
