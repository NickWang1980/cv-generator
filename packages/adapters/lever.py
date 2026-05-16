from __future__ import annotations

from playwright.async_api import Page

from packages.adapters.base import FieldFillPlan
from packages.adapters.generic_dom_visual import GenericDomVisualAdapter
from packages.common.logging import get_logger

logger = get_logger(__name__)


# Lever's hosted forms (``jobs.lever.co``) use ``name`` attributes consistently.
LEVER_FIELD_MAP: list[tuple[str, str, str]] = [
    # (css selector, profile key, field_type)
    ("input[name=name]", "full_name", "text"),
    ("input[name=email]", "email", "email"),
    ("input[name=phone]", "phone", "text"),
    ("input[name=org]", "current_company", "text"),
    ("input[name=urls\\[LinkedIn\\]]", "linkedin", "url"),
]


class LeverAdapter(GenericDomVisualAdapter):
    """Adapter for Lever-hosted application pages (``jobs.lever.co``)."""

    name = "lever"

    async def matches(self, page: Page) -> bool:
        url = (page.url or "").lower()
        return "jobs.lever.co" in url

    async def plan(
        self, page: Page, profile_json: dict, cv_path: str
    ) -> list[FieldFillPlan]:
        items: list[FieldFillPlan] = []
        seen: set[str] = set()

        profile = profile_json or {}
        # Lever uses a single ``name`` field; derive it if only first+last present.
        if "full_name" not in profile:
            first = profile.get("first_name", "")
            last = profile.get("last_name", "")
            joined = f"{first} {last}".strip()
            if joined:
                profile = {**profile, "full_name": joined}

        for selector, profile_key, field_type in LEVER_FIELD_MAP:
            value = profile.get(profile_key)
            if not value:
                continue
            try:
                handle = await page.query_selector(selector)
            except Exception:  # noqa: BLE001
                handle = None
            if not handle:
                continue
            items.append(
                FieldFillPlan(
                    locator=selector,
                    value=str(value),
                    field_type=field_type,
                    label=profile_key,
                    confidence=1.0,
                )
            )
            seen.add(selector)

        if cv_path:
            for selector in (
                "input[type=file][name=resume]",
                "input[type=file]",
            ):
                try:
                    handle = await page.query_selector(selector)
                except Exception:  # noqa: BLE001
                    handle = None
                if handle:
                    items.append(
                        FieldFillPlan(
                            locator=selector,
                            value=cv_path,
                            field_type="file",
                            label="resume",
                            confidence=1.0,
                        )
                    )
                    seen.add(selector)
                    break

        try:
            generic_plan = await super().plan(page, profile, cv_path)
            for item in generic_plan:
                if item.locator not in seen:
                    items.append(item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("lever_generic_fallback_failed", error=str(exc))

        return items
