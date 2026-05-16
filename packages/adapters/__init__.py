from __future__ import annotations

from playwright.async_api import Page

from packages.adapters.base import AdapterResult, FieldFillPlan, FormAdapter
from packages.adapters.generic_dom_visual import GenericDomVisualAdapter
from packages.adapters.greenhouse import GreenhouseAdapter
from packages.adapters.ibm_kenexa import IBMKenexaAdapter
from packages.adapters.lever import LeverAdapter
from packages.adapters.workday import WorkdayAdapter
from packages.common.logging import get_logger

__all__ = [
    "AdapterResult",
    "FieldFillPlan",
    "FormAdapter",
    "GenericDomVisualAdapter",
    "GreenhouseAdapter",
    "IBMKenexaAdapter",
    "LeverAdapter",
    "WorkdayAdapter",
    "resolve_adapter",
]

logger = get_logger(__name__)


# Registration order matters: more specific adapters are probed first; the
# generic catch-all MUST always be last so it acts as the fallback.
_REGISTERED_ADAPTERS: list[FormAdapter] = [
    WorkdayAdapter(),
    GreenhouseAdapter(),
    LeverAdapter(),
    IBMKenexaAdapter(),
    GenericDomVisualAdapter(),
]


async def resolve_adapter(page: Page) -> FormAdapter:
    """Walk the registered adapters in order; return the first one whose
    :meth:`matches` returns True.  The generic adapter is always last and its
    ``matches`` is ``True`` so this function never returns ``None``."""
    for adapter in _REGISTERED_ADAPTERS:
        try:
            if await adapter.matches(page):
                logger.info("adapter_resolved", adapter=adapter.name, url=page.url)
                return adapter
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "adapter_match_failed", adapter=adapter.name, error=str(exc)
            )
    # Defensive — generic adapter is always last and always matches.
    return _REGISTERED_ADAPTERS[-1]
