from __future__ import annotations

from typing import Callable

from packages.llm.base import LLMProvider, PROVIDER_DEFAULT_BASE_URLS
from packages.llm.providers.anthropic_provider import AnthropicProvider
from packages.llm.providers.doubao_provider import DoubaoProvider
from packages.llm.providers.gemini_provider import GeminiProvider
from packages.llm.providers.openai_provider import OpenAIProvider
from packages.llm.providers.qwen_provider import QwenProvider


_PROVIDER_REGISTRY: dict[str, Callable[..., LLMProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "doubao": DoubaoProvider,
    "qwen": QwenProvider,
}


def get_provider(
    provider_name: str,
    api_key: str,
    base_url: str | None = None,
) -> LLMProvider:
    """Factory returning a concrete LLMProvider adapter for ``provider_name``.

    Parameters
    ----------
    provider_name:
        One of ``"openai"``, ``"anthropic"``, ``"gemini"``, ``"doubao"``,
        ``"qwen"`` (case-insensitive).
    api_key:
        Plaintext API key for the upstream provider.
    base_url:
        Optional override for the provider's API base URL. When ``None``,
        each adapter falls back to the value in
        :data:`PROVIDER_DEFAULT_BASE_URLS` (or its SDK's built-in default).
    """
    key = (provider_name or "").strip().lower()
    if key not in _PROVIDER_REGISTRY:
        supported = ", ".join(sorted(_PROVIDER_REGISTRY)) or "<none>"
        raise ValueError(
            f"Unsupported LLM provider: {provider_name!r}. "
            f"Supported providers: {supported}."
        )
    resolved_base_url = base_url or PROVIDER_DEFAULT_BASE_URLS.get(key)
    return _PROVIDER_REGISTRY[key](api_key=api_key, base_url=resolved_base_url)


__all__ = [
    "AnthropicProvider",
    "DoubaoProvider",
    "GeminiProvider",
    "OpenAIProvider",
    "QwenProvider",
    "get_provider",
]
