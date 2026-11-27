"""Gemini gateway: the ONLY module that talks to Gemini (§8.4, ARCHITECTURE.md).

Every model call here is preceded by `guards.charge(kind)`, which refuses the
call before it is made once a daily cap or the kill switch hits.
tests/test_paid_call_boundary.py enforces both rules.

SDK retries are forced off: one charge() must mean at most one billed call.
"""

import asyncio
import logging
from typing import TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app import guards
from app.config import Settings

log = logging.getLogger("mint.gemini")

T = TypeVar("T", bound=BaseModel)


class GeminiError(Exception):
    """The call was made (and charged) but failed: API error, timeout, refusal."""


class ModelOutputInvalid(GeminiError):
    """The model answered, but not with valid JSON for the schema. Counts as a FAIL, never a pass."""


class Gemini:
    def __init__(self, settings: Settings, client: "genai.Client | None" = None):
        if not settings.gemini_api_key:
            raise GeminiError("GEMINI_API_KEY is not set")
        if not (settings.vision_model and settings.image_model):
            raise GeminiError("VISION_MODEL and IMAGE_MODEL must be set")
        self._s = settings
        self._client = client or genai.Client(
            api_key=settings.gemini_api_key.get_secret_value(),
            http_options=types.HttpOptions(
                timeout=int(settings.gemini_timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),  # no hidden billed retries
            ),
        )

    @property
    def judge_model(self) -> str:
        """§6.1 judge: JUDGE_MODEL if set, else the inspection model."""
        return self._s.judge_model or self._s.vision_model

    async def vision_json(self, images: list[tuple[bytes, str]], prompt: str, schema: type[T], model: str | None = None) -> T:
        """Images + prompt in, schema-validated JSON out (§4, §6.1). Charges one vision call."""
        contents = [types.Part.from_bytes(data=data, mime_type=mime) for data, mime in images]
        contents.append(prompt)
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.0,
        )
        guards.charge("vision", self._s)
        response = await self._call(model or self._s.vision_model, contents, config)
        text = response.text or ""
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            raise ModelOutputInvalid(f"{schema.__name__}: {e.error_count()} validation errors") from None

    async def edit_photo(self, image: bytes, mime: str, prompt: str, aspect_ratio: str | None = None) -> tuple[bytes, str] | None:
        """Photo + edit prompt in, edited photo out (§5). Charges one edit call.

        Returns None when the model replies without an image (safety block,
        text-only answer): the caller treats that as a failed attempt (§9).
        """
        contents = [types.Part.from_bytes(data=image, mime_type=mime), prompt]
        config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio) if aspect_ratio else None,
        )
        guards.charge("edit", self._s)
        response = await self._call(self._s.image_model, contents, config)
        for candidate in response.candidates or []:
            for part in (candidate.content.parts if candidate.content else None) or []:
                blob = part.inline_data
                if blob and blob.data and (blob.mime_type or "").startswith("image/"):
                    return blob.data, blob.mime_type
        log.info("edit returned no image (finish_reason=%s)", _finish_reason(response))
        return None

    async def _call(self, model: str, contents, config) -> types.GenerateContentResponse:
        try:
            return await asyncio.wait_for(
                self._client.aio.models.generate_content(model=model, contents=contents, config=config),
                timeout=self._s.gemini_timeout_seconds + 5,  # backstop over the SDK timeout
            )
        except TimeoutError:
            raise GeminiError(f"{model}: timeout") from None
        except errors.APIError as e:
            raise GeminiError(f"{model}: API error {e.code} {getattr(e, 'status', '')}".strip()) from None
        except Exception as e:  # noqa: BLE001 - network errors from the SDK's HTTP stack (e.g. ReadTimeout)
            name = type(e).__name__
            raise GeminiError(f"{model}: {'timeout' if 'Timeout' in name else name}") from None


def _finish_reason(response: types.GenerateContentResponse) -> str:
    try:
        return str(response.candidates[0].finish_reason)
    except (IndexError, TypeError, AttributeError):
        return "none"
