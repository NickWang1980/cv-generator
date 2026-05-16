from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from pydantic import BaseModel, Field, ValidationError, conint, confloat

from packages.llm.base import (
    LLMProvider,
    LLMResponse,
    Message,
    PROVIDER_DEFAULT_BASE_URLS,
)
from packages.llm.providers import get_provider
from packages.security.crypto import open_with_kek


log = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

CV_GENERATE_PROMPT_VERSION = "cv_generate_v1"
MATCH_SCORE_PROMPT_VERSION = "match_score_v1"
FORM_UNDERSTAND_PROMPT_VERSION = "form_understand_v1"
JD_KEYSKILLS_PROMPT_VERSION = "jd_keyskills_v1"

STRICTER_RETRY_SUFFIX = (
    "\n\nIMPORTANT: Your previous response could not be parsed as JSON. "
    "Respond with a SINGLE JSON object that EXACTLY matches the schema. "
    "Do NOT include any prose, markdown fences, comments, or trailing text. "
    "If you are unsure of a value, use an empty string or 0 rather than omitting the key."
)


# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------


class CVItem(BaseModel):
    title: str = ""
    company: str = ""
    dates: str = ""
    bullets: list[str] = Field(default_factory=list)


class CVSection(BaseModel):
    heading: str
    items: list[CVItem] = Field(default_factory=list)


class CVGenerationResult(BaseModel):
    summary: str
    sections: list[CVSection] = Field(default_factory=list)
    cv_html: str


class MatchDimensions(BaseModel):
    skills: conint(ge=0, le=100)
    title: conint(ge=0, le=100)
    seniority: conint(ge=0, le=100)
    location: conint(ge=0, le=100)
    education: conint(ge=0, le=100)


class MatchScoreResult(BaseModel):
    score: conint(ge=0, le=100)
    dimensions: MatchDimensions
    explanation: str = ""


class FormField(BaseModel):
    locator: str
    value: str = ""
    field_type: str = "text"
    confidence: confloat(ge=0.0, le=1.0) = 0.0
    label: str = ""


class FormFillResult(BaseModel):
    fields: list[FormField] = Field(default_factory=list)


class KeySkillsResult(BaseModel):
    skills: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LLMGatewayError(RuntimeError):
    """Base error for the LLM gateway."""


class LLMResponseParseError(LLMGatewayError):
    """Raised when the LLM response cannot be parsed into the expected schema."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_PROMPT_CACHE: dict[str, tuple[str, str]] = {}

_FENCE_RE = re.compile(r"^```(?:json|JSON)?\s*|\s*```\s*$", re.MULTILINE)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _load_prompt(name: str) -> tuple[str, str]:
    """Load a versioned prompt and return ``(system, user_template)``.

    Prompts live in ``packages/llm/prompts/<name>.md`` and contain two
    second-level headings: ``## SYSTEM`` and ``## USER``.
    """
    cached = _PROMPT_CACHE.get(name)
    if cached is not None:
        return cached

    path = PROMPTS_DIR / f"{name}.md"
    text = path.read_text(encoding="utf-8")

    # Find positions of "## SYSTEM" and "## USER" (case-insensitive).
    matches = list(re.finditer(r"^##\s+(SYSTEM|USER)\s*$", text, re.MULTILINE | re.IGNORECASE))
    if len(matches) < 2:
        raise LLMGatewayError(f"Prompt {name!r} is missing SYSTEM/USER sections.")

    sections: dict[str, str] = {}
    for i, m in enumerate(matches):
        label = m.group(1).upper()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections[label] = text[start:end].strip()

    if "SYSTEM" not in sections or "USER" not in sections:
        raise LLMGatewayError(f"Prompt {name!r} is missing SYSTEM/USER sections.")

    pair = (sections["SYSTEM"], sections["USER"])
    _PROMPT_CACHE[name] = pair
    return pair


def _fill_placeholders(template: str, values: Mapping[str, str]) -> str:
    result = template
    for key, val in values.items():
        result = result.replace("{{" + key + "}}", val)
    return result


def _extract_json(text: str) -> Any:
    """Best-effort JSON extraction from an LLM text response."""
    if text is None:
        raise LLMResponseParseError("LLM returned no text.")

    candidate = text.strip()
    if not candidate:
        raise LLMResponseParseError("LLM returned empty text.")

    # Direct parse first.
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # Strip markdown fences and retry.
    stripped = _FENCE_RE.sub("", candidate).strip()
    if stripped and stripped != candidate:
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

    # Last resort: locate the first {...} block.
    match = _JSON_OBJECT_RE.search(candidate)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMResponseParseError(
                f"Could not parse JSON from LLM response: {exc}"
            ) from exc

    raise LLMResponseParseError("No JSON object found in LLM response.")


# ---------------------------------------------------------------------------
# LLM Gateway
# ---------------------------------------------------------------------------


class LLMGateway:
    """High-level gateway that turns an ``llm_configs`` row into structured calls.

    The gateway is responsible for:

    * Decrypting the row's ``api_key_enc`` blob via
      :func:`packages.security.crypto.open_with_kek`.
    * Instantiating the right :class:`LLMProvider` through
      :func:`packages.llm.providers.get_provider`.
    * Loading versioned prompts from ``packages/llm/prompts/``.
    * Parsing and validating the response with Pydantic models, retrying once
      with a stricter system message on JSON / schema failures.
    """

    def __init__(
        self,
        provider: LLMProvider,
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        provider_name: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        self._provider = provider
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._provider_name = provider_name or getattr(provider, "name", "unknown")
        self._extra: dict[str, Any] = dict(extra or {})

    # ------------------------------------------------------------------ #
    # Factory                                                            #
    # ------------------------------------------------------------------ #

    @classmethod
    def from_config_row(cls, row: Mapping[str, Any]) -> "LLMGateway":
        """Build a gateway from an ``llm_configs`` row.

        Expected keys (extra keys are ignored):

        - ``provider``         : provider name (e.g. ``"anthropic"``)
        - ``model_name``       : model identifier
        - ``api_key_enc``      : encrypted API key blob (bytes / memoryview /
                                  base64 string)
        - ``api_base_url``     : optional override for the provider base URL
        - ``temperature``      : optional float, defaults to 0.3
        - ``max_tokens``       : optional int, defaults to 4096
        - ``extra``            : optional provider-specific kwargs
        """
        provider_name = (row.get("provider") or "").strip().lower()
        if not provider_name:
            raise LLMGatewayError("llm_configs row is missing 'provider'.")

        model = row.get("model_name") or row.get("model")
        if not model:
            raise LLMGatewayError("llm_configs row is missing 'model_name'.")

        api_key_enc = row.get("api_key_enc")
        if api_key_enc is None:
            raise LLMGatewayError("llm_configs row is missing 'api_key_enc'.")

        # Normalise to bytes, then decrypt with the master KEK.
        if isinstance(api_key_enc, memoryview):
            blob = bytes(api_key_enc)
        elif isinstance(api_key_enc, (bytes, bytearray)):
            blob = bytes(api_key_enc)
        elif isinstance(api_key_enc, str):
            # Assume base64-encoded ciphertext for string columns.
            import base64

            blob = base64.b64decode(api_key_enc)
        else:
            raise LLMGatewayError(
                f"Unsupported type for api_key_enc: {type(api_key_enc)!r}."
            )

        try:
            api_key = open_with_kek(blob).decode("utf-8")
        except Exception as exc:  # pragma: no cover - cryptography errors
            raise LLMGatewayError(f"Failed to decrypt api_key_enc: {exc}") from exc

        base_url = row.get("api_base_url") or PROVIDER_DEFAULT_BASE_URLS.get(
            provider_name
        )
        provider = get_provider(provider_name, api_key=api_key, base_url=base_url)

        temperature = float(row.get("temperature", 0.3))
        max_tokens = int(row.get("max_tokens", 4096))
        extra = row.get("extra") or {}

        return cls(
            provider,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            provider_name=provider_name,
            extra=extra if isinstance(extra, Mapping) else {},
        )

    # ------------------------------------------------------------------ #
    # Properties                                                         #
    # ------------------------------------------------------------------ #

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model(self) -> str:
        return self._model

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    async def generate_cv(
        self,
        profile_dict: Mapping[str, Any],
        jd_text: str,
    ) -> dict[str, Any]:
        system, user_template = _load_prompt(CV_GENERATE_PROMPT_VERSION)
        user = _fill_placeholders(
            user_template,
            {
                "profile_json": _dumps(profile_dict),
                "jd_text": jd_text or "",
            },
        )
        result = await self._call_structured(
            system=system,
            user=user,
            model_cls=CVGenerationResult,
            prompt_version=CV_GENERATE_PROMPT_VERSION,
        )
        payload = result.model.model_dump()
        payload["_meta"] = result.meta
        return payload

    async def score_match(
        self,
        profile_dict: Mapping[str, Any],
        jd_text: str,
    ) -> dict[str, Any]:
        system, user_template = _load_prompt(MATCH_SCORE_PROMPT_VERSION)
        user = _fill_placeholders(
            user_template,
            {
                "profile_json": _dumps(profile_dict),
                "jd_text": jd_text or "",
            },
        )
        result = await self._call_structured(
            system=system,
            user=user,
            model_cls=MatchScoreResult,
            prompt_version=MATCH_SCORE_PROMPT_VERSION,
        )
        payload = result.model.model_dump()
        payload["_meta"] = result.meta
        return payload

    async def extract_skills(self, jd_text: str) -> list[str]:
        system, user_template = _load_prompt(JD_KEYSKILLS_PROMPT_VERSION)
        user = _fill_placeholders(user_template, {"jd_text": jd_text or ""})
        result = await self._call_structured(
            system=system,
            user=user,
            model_cls=KeySkillsResult,
            prompt_version=JD_KEYSKILLS_PROMPT_VERSION,
        )
        # Normalise: lowercase, dedupe, trim.
        seen: set[str] = set()
        cleaned: list[str] = []
        for s in result.model.skills:
            if not isinstance(s, str):
                continue
            norm = s.strip().lower()
            if norm and norm not in seen:
                seen.add(norm)
                cleaned.append(norm)
        return cleaned

    async def understand_form(
        self,
        descriptors: Sequence[Mapping[str, Any]],
        profile_dict: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        system, user_template = _load_prompt(FORM_UNDERSTAND_PROMPT_VERSION)
        user = _fill_placeholders(
            user_template,
            {
                "descriptors_json": _dumps(list(descriptors)),
                "profile_json": _dumps(profile_dict),
            },
        )
        result = await self._call_structured(
            system=system,
            user=user,
            model_cls=FormFillResult,
            prompt_version=FORM_UNDERSTAND_PROMPT_VERSION,
        )
        return [f.model_dump() for f in result.model.fields]

    # ------------------------------------------------------------------ #
    # Internal call + retry                                              #
    # ------------------------------------------------------------------ #

    async def _call_structured(
        self,
        *,
        system: str,
        user: str,
        model_cls: type[BaseModel],
        prompt_version: str,
    ) -> "_StructuredCallResult":
        attempts: list[dict[str, Any]] = []

        # Attempt 1 — normal system prompt.
        first_resp = await self._chat(system=system, user=user)
        attempts.append(
            {
                "tokens_in": first_resp.tokens_in,
                "tokens_out": first_resp.tokens_out,
            }
        )
        try:
            parsed = _extract_json(first_resp.text)
            model = model_cls.model_validate(parsed)
            return _StructuredCallResult(
                model=model,
                meta=self._build_meta(prompt_version, attempts, retried=False),
            )
        except (LLMResponseParseError, ValidationError) as first_err:
            log.warning(
                "LLM response failed validation on first attempt (%s); retrying with stricter prompt: %s",
                prompt_version,
                first_err,
            )

        # Attempt 2 — stricter system prompt.
        stricter_system = system + STRICTER_RETRY_SUFFIX
        second_resp = await self._chat(system=stricter_system, user=user)
        attempts.append(
            {
                "tokens_in": second_resp.tokens_in,
                "tokens_out": second_resp.tokens_out,
            }
        )
        try:
            parsed = _extract_json(second_resp.text)
            model = model_cls.model_validate(parsed)
            return _StructuredCallResult(
                model=model,
                meta=self._build_meta(prompt_version, attempts, retried=True),
            )
        except (LLMResponseParseError, ValidationError) as exc:
            raise LLMResponseParseError(
                f"LLM response for prompt {prompt_version!r} failed validation "
                f"after retry: {exc}"
            ) from exc

    async def _chat(self, *, system: str, user: str) -> LLMResponse:
        messages = [
            Message(role="system", content=system),
            Message(role="user", content=user),
        ]
        return await self._provider.chat(
            messages,
            model=self._model,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
        )

    def _build_meta(
        self,
        prompt_version: str,
        attempts: list[dict[str, Any]],
        *,
        retried: bool,
    ) -> dict[str, Any]:
        tokens_in = sum(a.get("tokens_in", 0) or 0 for a in attempts)
        tokens_out = sum(a.get("tokens_out", 0) or 0 for a in attempts)
        return {
            "provider": self._provider_name,
            "model": self._model,
            "prompt_version": prompt_version,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "retried": retried,
            "attempts": len(attempts),
        }


class _StructuredCallResult:
    __slots__ = ("model", "meta")

    def __init__(self, model: BaseModel, meta: dict[str, Any]) -> None:
        self.model = model
        self.meta = meta


def _dumps(obj: Any) -> str:
    """Compact JSON dump that tolerates non-serialisable objects."""
    return json.dumps(obj, ensure_ascii=False, default=_json_default)


def _json_default(obj: Any) -> Any:
    # Best-effort fallback for dataclasses, sets, datetimes, etc.
    if hasattr(obj, "isoformat"):
        try:
            return obj.isoformat()
        except Exception:  # pragma: no cover
            pass
    if hasattr(obj, "__dict__"):
        return {k: v for k, v in obj.__dict__.items() if not k.startswith("_")}
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    return str(obj)


__all__ = [
    "CVGenerationResult",
    "CVItem",
    "CVSection",
    "FormField",
    "FormFillResult",
    "KeySkillsResult",
    "LLMGateway",
    "LLMGatewayError",
    "LLMResponseParseError",
    "MatchDimensions",
    "MatchScoreResult",
]
