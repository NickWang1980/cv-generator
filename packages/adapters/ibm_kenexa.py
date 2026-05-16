from __future__ import annotations

from playwright.async_api import Page

from packages.adapters.base import FieldFillPlan
from packages.adapters.generic_dom_visual import GenericDomVisualAdapter
from packages.common.logging import get_logger

logger = get_logger(__name__)


# IBM's BrassRing / Kenexa portal uses opaque, framework-generated IDs.  These
# selectors are best-effort guesses based on observed field naming patterns —
# they should still work for the majority of postings but the generic LLM pass
# is relied upon for everything else.
IBM_KENEXA_FIELD_MAP: list[tuple[str, str, str, float]] = [
    # (selector, profile key, field_type, confidence)
    # First / last name — BrassRing form fields are usually ``ftext`` inputs.
    ("input[name*='firstName' i]", "first_name", "text", 0.9),
    ("input[id*='firstName' i]", "first_name", "text", 0.85),
    ("input[name*='lastName' i]", "last_name", "text", 0.9),
    ("input[id*='lastName' i]", "last_name", "text", 0.85),
    # Email — usually flagged with ``email`` in the id or aria-label.
    ("input[type=email]", "email", "email", 0.95),
    ("input[name*='email' i]", "email", "email", 0.9),
    # Phone fields.
    ("input[name*='phone' i]", "phone", "text", 0.85),
    ("input[name*='Phone' i]", "phone", "text", 0.85),
    # Address line 1 / city / postal code.
    ("input[name*='address' i]", "address", "text", 0.7),
    ("input[name*='city' i]", "city", "text", 0.7),
    ("input[name*='postal' i]", "postal_code", "text", 0.7),
    ("input[name*='zip' i]", "postal_code", "text", 0.7),
]


class IBMKenexaAdapter(GenericDomVisualAdapter):
    """Adapter for IBM Kenexa BrassRing application portals.

    Domains: ``ibm.kenexa.com``, ``careers.ibm.com/apply`` (and other tenants
    hosted on the same BrassRing platform).  Field selectors are guess-style
    — see comments above each entry — and we rely on the generic LLM pass to
    cover anything we miss.
    """

    name = "ibm_kenexa"

    async def matches(self, page: Page) -> bool:
        url = (page.url or "").lower()
        return "ibm.kenexa.com" in url or "careers.ibm.com/apply" in url

    async def plan(
        self, page: Page, profile_json: dict, cv_path: str
    ) -> list[FieldFillPlan]:
        items: list[FieldFillPlan] = []
        seen: set[str] = set()
        # BrassRing ofen renders multiple matching inputs; only the first
        # *visible* one should win.
        used_profile_keys: set[str] = set()

        for selector, profile_key, field_type, confidence in IBM_KENEXA_FIELD_MAP:
            if profile_key in used_profile_keys:
                continue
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
                    confidence=confidence,
                )
            )
            seen.add(selector)
            used_profile_keys.add(profile_key)

        # Resume upload — BrassRing usually names the input ``resume`` or
        # ``attachFile`` but we just take the first available file input.
        if cv_path:
            for selector in (
                "input[type=file][name*='resume' i]",
                "input[type=file][name*='attach' i]",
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
                            confidence=0.8,
                        )
                    )
                    seen.add(selector)
                    break

        # Generic LLM pass for everything else.
        try:
            generic_plan = await super().plan(page, profile_json, cv_path)
            for item in generic_plan:
                if item.locator not in seen:
                    items.append(item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("ibm_kenexa_generic_fallback_failed", error=str(exc))

        return items
