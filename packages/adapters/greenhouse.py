from __future__ import annotations

from playwright.async_api import Page

from packages.adapters.base import FieldFillPlan
from packages.adapters.generic_dom_visual import GenericDomVisualAdapter
from packages.common.logging import get_logger

logger = get_logger(__name__)


# Greenhouse uses very stable hard-coded IDs on its hosted application page.
GREENHOUSE_FIELD_MAP: list[tuple[str, str, str]] = [
    # (css selector, profile key, field_type)
    ("#first_name", "first_name", "text"),
    ("#last_name", "last_name", "text"),
    ("#email", "email", "email"),
    ("#phone", "phone", "text"),
]


class GreenhouseAdapter(GenericDomVisualAdapter):
    """Adapter for Greenhouse hosted job boards (``boards.greenhouse.io``)."""

    name = "greenhouse"

    async def matches(self, page: Page) -> bool:
        url = (page.url or "").lower()
        if "greenhouse.io" in url:
            return True
        try:
            handle = await page.query_selector("#application")
            return handle is not None
        except Exception:  # noqa: BLE001
            return False

    async def plan(
        self, page: Page, profile_json: dict, cv_path: str
    ) -> list[FieldFillPlan]:
        items: list[FieldFillPlan] = []
        seen: set[str] = set()

        for selector, profile_key, field_type in GREENHOUSE_FIELD_MAP:
            value = (profile_json or {}).get(profile_key)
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

        # Resume upload — Greenhouse exposes ``#resume`` as a hidden file input.
        if cv_path:
            for selector in ("#resume", "input[type=file][name=resume]"):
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

        # Allow LLM to map any custom fields the board added.
        try:
            generic_plan = await super().plan(page, profile_json, cv_path)
            for item in generic_plan:
                if item.locator not in seen:
                    items.append(item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("greenhouse_generic_fallback_failed", error=str(exc))

        return items
