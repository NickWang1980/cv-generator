from __future__ import annotations

from typing import Any, AsyncIterator

import google.generativeai as genai

from packages.llm.base import LLMChunk, LLMProvider, LLMResponse, Message


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, base_url: str | None = None):
        configure_kwargs: dict[str, Any] = {"api_key": api_key}
        # google-generativeai routes through google-api-core client_options.
        if base_url:
            configure_kwargs["client_options"] = {"api_endpoint": base_url}
        genai.configure(**configure_kwargs)

    @staticmethod
    def _split_messages(
        messages: list[Message],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                system_parts.append(m.content)
                continue
            # Gemini expects roles "user" and "model".
            role = "model" if m.role == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m.content}]})
        system_instruction = "\n\n".join(system_parts) if system_parts else None
        return system_instruction, contents

    def _build_model(
        self,
        model: str,
        system_instruction: str | None,
        temperature: float,
        max_tokens: int,
    ) -> Any:
        generation_config = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        kwargs: dict[str, Any] = {
            "model_name": model,
            "generation_config": generation_config,
        }
        if system_instruction is not None:
            kwargs["system_instruction"] = system_instruction
        return genai.GenerativeModel(**kwargs)

    async def chat(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        **kw: Any,
    ) -> LLMResponse:
        system_instruction, contents = self._split_messages(messages)
        gen_model = self._build_model(model, system_instruction, temperature, max_tokens)
        resp = await gen_model.generate_content_async(contents)

        text = getattr(resp, "text", "") or ""
        usage = getattr(resp, "usage_metadata", None)
        tokens_in = getattr(usage, "prompt_token_count", 0) if usage else 0
        tokens_out = getattr(usage, "candidates_token_count", 0) if usage else 0

        raw: dict[str, Any]
        if hasattr(resp, "to_dict"):
            try:
                raw = resp.to_dict()
            except Exception:  # pragma: no cover - defensive
                raw = {"text": text}
        else:
            raw = {"text": text}

        return LLMResponse(
            text=text,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            raw=raw,
        )

    async def stream(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        **kw: Any,
    ) -> AsyncIterator[LLMChunk]:
        system_instruction, contents = self._split_messages(messages)
        gen_model = self._build_model(model, system_instruction, temperature, max_tokens)
        resp = await gen_model.generate_content_async(contents, stream=True)
        async for chunk in resp:
            delta = getattr(chunk, "text", "") or ""
            if delta:
                yield LLMChunk(delta=delta, done=False)
        yield LLMChunk(delta="", done=True)
