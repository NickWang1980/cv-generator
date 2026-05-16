from __future__ import annotations
from dataclasses import dataclass, field
from typing import Protocol
from playwright.async_api import Page


@dataclass
class FieldFillPlan:
    locator: str        # Playwright selector
    value: str
    field_type: str     # 'text' | 'email' | 'select' | 'file' | 'checkbox' | 'radio' | 'textarea'
    label: str | None = None
    confidence: float = 1.0  # 0–1, used to surface "needs review" in UI


@dataclass
class AdapterResult:
    success: bool
    submitted: bool
    confirmation_url: str | None = None
    screenshots: list[str] = field(default_factory=list)  # filepaths
    error: str | None = None


class FormAdapter(Protocol):
    name: str

    async def matches(self, page: Page) -> bool:
        """Quick heuristic: return True if this adapter recognizes the page."""
        ...

    async def plan(self, page: Page, profile_json: dict, cv_path: str) -> list[FieldFillPlan]:
        """Inspect DOM / call LLM and return a fill plan."""
        ...

    async def execute(
        self, page: Page, plan: list[FieldFillPlan], *, confirm_before_submit: bool = True
    ) -> AdapterResult: ...
