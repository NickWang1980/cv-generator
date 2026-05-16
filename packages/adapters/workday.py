from __future__ import annotations

import tempfile

from playwright.async_api import Page

from packages.adapters.base import AdapterResult, FieldFillPlan
from packages.adapters.generic_dom_visual import GenericDomVisualAdapter
from packages.common.logging import get_logger

logger = get_logger(__name__)


# Mapping of Workday ``data-automation-id`` -> profile JSON path.  Workday
# consistently labels its inputs via this attribute across tenants.
WORKDAY_FIELD_MAP: list[tuple[str, str, str]] = [
    # (data-automation-id, profile_key, field_type)
    ("firstName", "first_name", "text"),
    ("legalNameSection_firstName", "first_name", "text"),
    ("lastName", "last_name", "text"),
    ("legalNameSection_lastName", "last_name", "text"),
    ("email", "email", "email"),
    ("phoneNumber", "phone", "text"),
    ("phone-number", "phone", "text"),
    ("addressLine1", "address", "text"),
    ("addressSection_addressLine1", "address", "text"),
    ("city", "city", "text"),
    ("postalCode", "postal_code", "text"),
]


class WorkdayAdapter(GenericDomVisualAdapter):
    """Adapter for Workday-hosted application portals (``*.myworkdayjobs.com``).

    Workday spreads the application across multiple "next button" pages.  The
    plan therefore only addresses the *current* page, and :meth:`execute` walks
    the wizard by clicking the bottom navigation between steps.
    """

    name = "workday"

    async def matches(self, page: Page) -> bool:
        url = (page.url or "").lower()
        return "workday.com" in url or ".myworkdayjobs.com" in url

    async def plan(
        self, page: Page, profile_json: dict, cv_path: str
    ) -> list[FieldFillPlan]:
        items: list[FieldFillPlan] = []
        seen_locators: set[str] = set()

        for automation_id, profile_key, field_type in WORKDAY_FIELD_MAP:
            value = (profile_json or {}).get(profile_key)
            if not value:
                continue
            locator = f"[data-automation-id='{automation_id}']"
            try:
                handle = await page.query_selector(locator)
            except Exception:  # noqa: BLE001
                handle = None
            if not handle:
                continue
            items.append(
                FieldFillPlan(
                    locator=locator,
                    value=str(value),
                    field_type=field_type,
                    label=automation_id,
                    confidence=1.0,
                )
            )
            seen_locators.add(locator)

        # Resume upload — Workday tends to expose ``input[type=file]`` either
        # bare or hidden behind a custom drop area.
        if cv_path:
            file_locator = "input[type=file]"
            try:
                handle = await page.query_selector(file_locator)
            except Exception:  # noqa: BLE001
                handle = None
            if handle:
                items.append(
                    FieldFillPlan(
                        locator=file_locator,
                        value=cv_path,
                        field_type="file",
                        label="resume",
                        confidence=1.0,
                    )
                )

        # Anything we did not handle directly falls through to the generic
        # LLM-driven planner so we can pick up unusual fields.
        try:
            generic_plan = await super().plan(page, profile_json, cv_path)
            for item in generic_plan:
                if item.locator not in seen_locators:
                    items.append(item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("workday_generic_fallback_failed", error=str(exc))

        return items

    async def _click_next_if_present(self, page: Page) -> bool:
        try:
            handle = await page.query_selector(
                "[data-automation-id='bottom-navigation-next-button']"
            )
            if handle:
                await handle.click()
                try:
                    await page.wait_for_load_state("networkidle", timeout=10000)
                except Exception:  # noqa: BLE001
                    pass
                return True
        except Exception as exc:  # noqa: BLE001
            logger.debug("workday_next_click_failed", error=str(exc))
        return False

    async def execute(
        self,
        page: Page,
        plan: list[FieldFillPlan],
        *,
        confirm_before_submit: bool = True,
    ) -> AdapterResult:
        result = AdapterResult(success=False, submitted=False, screenshots=[])
        try:
            if await self._has_captcha(page):
                return AdapterResult(
                    success=False,
                    submitted=False,
                    screenshots=result.screenshots,
                    error="captcha_required",
                )

            for item in plan:
                try:
                    await self._apply_field(page, item)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "workday_field_fill_failed",
                        locator=item.locator,
                        error=str(exc),
                    )
                    continue
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    shot_path = tmp.name
                try:
                    await page.screenshot(path=shot_path)
                    result.screenshots.append(shot_path)
                except Exception:  # noqa: BLE001
                    pass

            # Walk through any subsequent wizard pages — best effort.
            await self._click_next_if_present(page)

            if confirm_before_submit:
                return AdapterResult(
                    success=True,
                    submitted=False,
                    confirmation_url=page.url,
                    screenshots=result.screenshots,
                )

            submit_selectors = [
                "[data-automation-id='bottom-navigation-submit-button']",
                "[data-automation-id='wizardSubmitButton']",
                "button:has-text('Submit')",
                "button:has-text('Apply')",
            ]
            clicked = False
            for sel in submit_selectors:
                try:
                    handle = await page.query_selector(sel)
                    if handle:
                        await handle.click()
                        clicked = True
                        break
                except Exception:  # noqa: BLE001
                    continue
            if not clicked:
                return AdapterResult(
                    success=False,
                    submitted=False,
                    screenshots=result.screenshots,
                    error="submit_button_not_found",
                )

            try:
                await page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:  # noqa: BLE001
                pass

            return AdapterResult(
                success=True,
                submitted=True,
                confirmation_url=page.url,
                screenshots=result.screenshots,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("workday_execute_failed")
            return AdapterResult(
                success=False,
                submitted=False,
                screenshots=result.screenshots,
                error=str(exc),
            )
