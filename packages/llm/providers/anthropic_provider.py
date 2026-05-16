from __future__ import annotations

from typing import Any, AsyncIterator

from anthropic import AsyncAnthropic

from packages.llm.base import LLMChunk, LLMProvider, LLMResponse, Message


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, base_url: str | None = None):
        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = AsyncAnthropic(**kwargs)

    @staticmethod
    def _split_messages(
        messages: list[Message],
    ) -> tuple[str | None, list[dict[str, str]]]:
        system_parts: list[str] = []
        chat_messages: list[dict[str, str]] = []
        for m in messages:
            if m.role == "system":
                system_parts.append(m.content)
            else:
                # Anthropic accepts only "user" or "assistant" for messages[].
                role = "assistant" if m.role == "assistant" else "user"
                chat_messages.append({"role": role, "content": m.content})
        system_msg = "\n\n".join(system_parts) if system_parts else None
        return system_msg, chat_messages

    async def chat(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        **kw: Any,
    ) -> LLMResponse:
        system_msg, chat_messages = self._split_messages(messages)
        create_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": chat_messages,
        }
        if system_msg is not None:
            create_kwargs["system"] = system_msg
        resp = await self._client.messages.create(**create_kwargs)

        # Concatenate any text blocks in the content list.
        text_parts: list[str] = []
        for block in resp.content or []:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text_parts.append(getattr(block, "text", "") or "")
        text = "".join(text_parts)

        usage = getattr(resp, "usage", None)
        tokens_in = getattr(usage, "input_tokens", 0) if usage else 0
        tokens_out = getattr(usage, "output_tokens", 0) if usage else 0

        raw: dict[str, Any]
        if hasattr(resp, "model_dump"):
            raw = resp.model_dump()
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
        system_msg, chat_messages = self._split_messages(messages)
        stream_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": chat_messages,
        }
        if system_msg is not None:
            stream_kwargs["system"] = system_msg

        async with self._client.messages.stream(**stream_kwargs) as stream:
            async for delta in stream.text_stream:
                if delta:
                    yield LLMChunk(delta=delta, done=False)
        yield LLMChunk(delta="", done=True)
