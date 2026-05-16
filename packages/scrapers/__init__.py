from __future__ import annotations

"""Playwright scrapers package for the openJobsPredator matrix job search.

Exports the base data classes / Protocol plus a ``get_scraper`` factory
that resolves a ``site_code`` to a concrete scraper instance.

See PRD §F3 (matrix search, lines 552-595), §11 (RPA, lines 1095-1102)
and §20.16 / §20.17 for the contract these scrapers fulfill.
"""

from typing import Any

from packages.scrapers.base import (
    JobListing,
    JobScraper,
    SearchInput,
    open_browser_context,
    polite_sleep_ms,
)

__all__ = [
    "JobListing",
    "JobScraper",
    "SearchInput",
    "open_browser_context",
    "polite_sleep_ms",
    "get_scraper",
]


def get_scraper(site_code: str) -> Any:
    """Return a fresh scraper instance for the given site_code.

    Recognised codes (PRD §F3.2 seed-sites):
        linkedin        -> LinkedInJobsScraper
        glassdoor       -> GlassdoorScraper
        foundit_sg      -> FounditSGScraper
        ibm_careers     -> IBMCareersScraper
        linkedin_profile-> LinkedInProfileScraper
        credly          -> CredlyScraper

    Raises ``ValueError`` for unknown codes.
    """
    code = (site_code or "").strip().lower()

    if code in ("linkedin", "linkedin_jobs"):
        from packages.scrapers.linkedin_jobs import LinkedInJobsScraper
        return LinkedInJobsScraper()
    if code == "glassdoor":
        from packages.scrapers.glassdoor import GlassdoorScraper
        return GlassdoorScraper()
    if code in ("foundit_sg", "foundit", "foundit-sg"):
        from packages.scrapers.foundit_sg import FounditSGScraper
        return FounditSGScraper()
    if code in ("ibm_careers", "ibm"):
        from packages.scrapers.ibm_careers import IBMCareersScraper
        return IBMCareersScraper()
    if code in ("linkedin_profile", "linkedin-profile"):
        from packages.scrapers.linkedin_profile import LinkedInProfileScraper
        return LinkedInProfileScraper()
    if code == "credly":
        from packages.scrapers.credly import CredlyScraper
        return CredlyScraper()

    raise ValueError(f"Unknown scraper site_code: {site_code!r}")
