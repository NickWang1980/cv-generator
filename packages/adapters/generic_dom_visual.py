from __future__ import annotations

import tempfile
from typing import Any

from playwright.async_api import Page

from packages.adapters.base import AdapterResult, FieldFillPlan, FormAdapter
from packages.common.logging import get_logger

logger = get_logger(__name__)


# Selectors that signal CAPTCHA presence on the page.
CAPTCHA_SELECTORS = [
    "iframe[src*=captcha]",
    "#captcha",
    ".g-recaptcha",
]

# Selectors used to locate a submit button when ``confirm_before_submit`` is False.
SUBMIT_SELECTORS = [
    "[type=submit]",
    "button:has-text('Submit')",
    "button:has-text('Apply')",
]

# Field controls we enumerate for the LLM mapping pass.
FIELD_QUERY = (
    "input:visible, textarea:visible, select:visible, [role=combobox]:visible"
)


class GenericDomVisualAdapter:
    """Catch-all adapter. Walks visible form controls, asks LLM to map them to profile fields,
    and falls back to OCR-on-screenshot for opaque widgets (canvas, custom shadow DOM)."""

    name = "generic"

    async def matches(self, page: Page) -> bool:
        return True  # always last in resolver chain

    # ------------------------------------------------------------------ helpers

    async def _describe_handle(self, page: Page, handle: Any) -> dict | None:
        """Build a serialisable descriptor for one form-control handle."""
        try:
            descriptor = await handle.evaluate(
                """el => {
                    const rect = el.getBoundingClientRect();
                    let label_text = '';
                    if (el.id) {
                        const lbl = document.querySelector(`label[for="${el.id}"]`);
                        if (lbl) label_text = (lbl.innerText || '').trim();
                    }
                    if (!label_text) {
                        const parentLabel = el.closest('label');
                        if (parentLabel) label_text = (parentLabel.innerText || '').trim();
                    }
                    return {
                        tag: el.tagName.toLowerCase(),
                        type: el.getAttribute('type') || '',
                        name: el.getAttribute('name') || '',
                        id: el.getAttribute('id') || '',
                        placeholder: el.getAttribute('placeholder') || '',
                        aria_label: el.getAttribute('aria-label') || '',
                        label_text: label_text,
                        required: el.hasAttribute('required') || el.getAttribute('aria-required') === 'true',
                        bounding_box: {
                            x: rect.x, y: rect.y, width: rect.width, height: rect.height
                        }
                    };
                }"""
            )
            return descriptor
        except Exception as exc:  # noqa: BLE001
            logger.warning("descriptor_failed", error=str(exc))
            return None

    async def _ocr_label_for(self, page: Page, descriptor: dict) -> str | None:
        """Screenshot the area immediately above an opaque widget and OCR a label."""
        bb = descriptor.get("bounding_box") or {}
        if not bb or bb.get("width", 0) <= 0 or bb.get("height", 0) <= 0:
            return None
        try:
            from packages.ocr.tesseract import ocr_image  # local import to keep optional

            crop = {
                "x": max(0, bb["x"] - 10),
                "y": max(0, bb["y"] - 30),
                "width": bb["width"] + 20,
                "height": 30,
            }
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                shot_path = tmp.name
            await page.screenshot(path=shot_path, clip=crop)
            text = ocr_image(shot_path)
            return (text or "").strip() or None
        except Exception as exc:  # noqa: BLE001
            logger.debug("ocr_label_failed", error=str(exc))
            return None

    # --------------------------------------------------------------------- plan

    async def plan(
        self, page: Page, profile_json: dict, cv_path: str
    ) -> list[FieldFillPlan]:
        handles = await page.query_selector_all(FIELD_QUERY)
        descriptors: list[dict] = []
        opaque: list[dict] = []
        for h in handles:
            desc = await self._describe_handle(page, h)
            if not desc:
                continue
            # If the descriptor has no usable label, try OCR as a fallback.
            if not any(
                desc.get(k)
                for k in ("label_text", "aria_label", "placeholder", "name", "id")
            ):
                opaque.append(desc)
            descriptors.append(desc)

        for desc in opaque:
            label = await self._ocr_label_for(page, desc)
            if label:
                desc["label_text"] = label

        # Inject CV path into profile so the LLM can map it to file inputs.
        enriched_profile = dict(profile_json or {})
        enriched_profile.setdefault("cv_path", cv_path)

        from packages.llm.gateway import LLMGateway  # local import to dodge cycles

        gateway = LLMGateway()
        raw_plan = await gateway.understand_form(
            {"descriptors": descriptors, "profile_json": enriched_profile}
        )

        plan_items: list[FieldFillPlan] = []
        for item in raw_plan or []:
            try:
                plan_items.append(
                    FieldFillPlan(
                        locator=item["locator"],
                        value=str(item.get("value", "")),
                        field_type=item.get("field_type", "text"),
                        label=item.get("label"),
                        confidence=float(item.get("confidence", 0.6)),
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("bad_llm_plan_item", error=str(exc), item=item)
        return plan_items

    # ------------------------------------------------------------------ execute

    async def _has_captcha(self, page: Page) -> bool:
        for sel in CAPTCHA_SELECTORS:
            try:
                handle = await page.query_selector(sel)
                if handle:
                    return True
            except Exception:  # noqa: BLE001
                continue
        return False

    async def _click_submit(self, page: Page) -> bool:
        for sel in SUBMIT_SELECTORS:
            try:
                handle = await page.query_selector(sel)
                if handle:
                    await handle.click()
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.debug("submit_attempt_failed", selector=sel, error=str(exc))
        return False

    async def _apply_field(self, page: Page, item: FieldFillPlan) -> None:
        ft = (item.field_type or "text").lower()
        locator = page.locator(item.locator)
        if ft in {"text", "email", "textarea", "tel", "phone", "url", "number"}:
            await locator.fill(item.value)
        elif ft == "select":
            await locator.select_option(item.value)
        elif ft == "file":
            await locator.set_input_files(item.value)
        elif ft in {"checkbox", "radio"}:
            if item.value and item.value.lower() in {"false", "0", "no"}:
                await locator.uncheck()
            else:
                await locator.check()
        else:
            # Unknown field types fall back to ``fill`` which is forgiving.
            await locator.fill(item.value)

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
                await self._apply_field(page, item)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    shot_path = tmp.name
                try:
                    await page.screenshot(path=shot_path)
                    result.screenshots.append(shot_path)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("screenshot_failed", error=str(exc))

            if await self._has_captcha(page):
                return AdapterResult(
                    success=False,
                    submitted=False,
                    screenshots=result.screenshots,
                    error="captcha_required",
                )

            if confirm_before_submit:
                return AdapterResult(
                    success=True,
                    submitted=False,
                    confirmation_url=page.url,
                    screenshots=result.screenshots,
                )

            clicked = await self._click_submit(page)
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
            logger.exception("generic_execute_failed")
            return AdapterResult(
                success=False,
                submitted=False,
                screenshots=result.screenshots,
                error=str(exc),
            )
