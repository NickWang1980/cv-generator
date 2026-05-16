from __future__ import annotations

from packages.llm.base import PROVIDER_DEFAULT_BASE_URLS
from packages.llm.providers.openai_provider import OpenAIProvider


class DoubaoProvider(OpenAIProvider):
    """ByteDance Doubao (Volcano Engine Ark) — OpenAI-compatible endpoint."""

    name = "doubao"

    def __init__(self, api_key: str, base_url: str | None = None):
        super().__init__(
            api_key=api_key,
            base_url=base_url or PROVIDER_DEFAULT_BASE_URLS["doubao"],
        )
