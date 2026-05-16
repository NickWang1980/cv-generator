from openai import AsyncOpenAI
from packages.llm.base import LLMProvider, Message, LLMResponse, LLMChunk
from typing import AsyncIterator, Any


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str | None = None):
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def chat(
        self, messages, *, model, temperature=0.3, max_tokens=4096, **kw
    ) -> LLMResponse:
        resp = await self._client.chat.completions.create(
            model=model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        c = resp.choices[0].message.content or ""
        u = resp.usage
        return LLMResponse(
            text=c,
            tokens_in=u.prompt_tokens if u else 0,
            tokens_out=u.completion_tokens if u else 0,
            raw=resp.model_dump(),
        )

    async def stream(
        self, messages, *, model, temperature=0.3, max_tokens=4096, **kw
    ) -> AsyncIterator[LLMChunk]:
        s = await self._client.chat.completions.create(
            model=model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in s:
            delta = chunk.choices[0].delta.content or ""
            yield LLMChunk(delta=delta, done=False)
        yield LLMChunk(delta="", done=True)
