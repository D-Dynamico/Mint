"""§8.4 gateway behaviour: charge before call, invalid JSON fails, no-image edits."""

import asyncio

import pytest
from google.genai import errors
from pydantic import BaseModel

from app import guards
from app.guards import CapReached, GenerationPaused
from app.pipeline.gemini import Gemini, GeminiError, ModelOutputInvalid
from tests.fakes import FakeGenai, image_response, no_image_response, text_response


class Small(BaseModel):
    ok: bool


def run(coro):
    return asyncio.run(coro)


def test_s8_4_vision_charges_then_calls(settings):
    fake = FakeGenai(text_response('{"ok": true}'))
    out = run(Gemini(settings, client=fake).vision_json([(b"img", "image/jpeg")], "p", Small))
    assert out.ok is True
    assert guards.spend.used("vision") == 1 and len(fake.calls) == 1
    call = fake.calls[0]
    assert call.model == "test-vision-model"
    assert call.config.response_mime_type == "application/json"


def test_s8_4_cap_reached_means_no_model_call(settings):
    fake = FakeGenai(text_response('{"ok": true}'))
    s = settings.model_copy(update={"daily_vision_cap": 0})
    with pytest.raises(CapReached):
        run(Gemini(s, client=fake).vision_json([(b"img", "image/jpeg")], "p", Small))
    assert fake.calls == []


def test_s8_4_kill_switch_means_no_model_call(settings):
    fake = FakeGenai(image_response(b"x"))
    s = settings.model_copy(update={"generation_enabled": False})
    with pytest.raises(GenerationPaused):
        run(Gemini(s, client=fake).edit_photo(b"img", "image/jpeg", "fix"))
    assert fake.calls == []


@pytest.mark.parametrize("bad", ["not json", "", '{"ok": "maybe"}', '{"other": 1}', "[]"])
def test_s6_1_invalid_model_json_is_a_failure(settings, bad):
    fake = FakeGenai(text_response(bad))
    with pytest.raises(ModelOutputInvalid):
        run(Gemini(settings, client=fake).vision_json([(b"img", "image/jpeg")], "p", Small))


def test_s8_4_failed_call_still_counted(settings):
    fake = FakeGenai(errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}}))
    with pytest.raises(GeminiError):
        run(Gemini(settings, client=fake).vision_json([(b"img", "image/jpeg")], "p", Small))
    assert guards.spend.used("vision") == 1


def test_s9_timeout_raises_gemini_error(settings):
    class Slow(FakeGenai):
        async def _generate(self, **kw):
            await asyncio.sleep(10)

    s = settings.model_copy(update={"gemini_timeout_seconds": 0.01})
    g = Gemini(s, client=Slow())
    import app.pipeline.gemini as gm
    # make the backstop tiny too
    orig = gm.asyncio.wait_for

    async def quick(aw, timeout):
        return await orig(aw, 0.05)

    gm.asyncio.wait_for = quick
    try:
        with pytest.raises(GeminiError, match="timeout"):
            run(g.vision_json([(b"img", "image/jpeg")], "p", Small))
    finally:
        gm.asyncio.wait_for = orig


def test_s5_edit_returns_image_bytes(settings):
    fake = FakeGenai(image_response(b"PNGDATA", "image/png"))
    out = run(Gemini(settings, client=fake).edit_photo(b"img", "image/jpeg", "fix", aspect_ratio="4:3"))
    assert out == (b"PNGDATA", "image/png")
    assert guards.spend.used("edit") == 1
    call = fake.calls[0]
    assert call.model == "test-image-model"
    assert call.config.response_modalities == ["IMAGE"]
    assert call.config.image_config.aspect_ratio == "4:3"


def test_s9_edit_without_image_returns_none(settings):
    fake = FakeGenai(no_image_response())
    assert run(Gemini(settings, client=fake).edit_photo(b"img", "image/jpeg", "fix")) is None
    assert guards.spend.used("edit") == 1  # still charged: the call was made


def test_s11_missing_key_or_models_rejected(settings):
    with pytest.raises(GeminiError):
        Gemini(settings.model_copy(update={"gemini_api_key": None}), client=FakeGenai())
    with pytest.raises(GeminiError):
        Gemini(settings.model_copy(update={"image_model": None}), client=FakeGenai())


def test_s8_4_sdk_retries_disabled(settings):
    g = Gemini(settings)  # real client construction, no request made
    opts = g._client._api_client._http_options
    assert opts.retry_options.attempts == 1
    assert opts.timeout == 60_000


def test_s9_sdk_network_timeout_becomes_gemini_error(settings):
    # Live run 2026-11-27: the SDK raised httpx2.ReadTimeout, which escaped the gateway.
    class ReadTimeout(Exception):
        pass

    fake = FakeGenai(ReadTimeout("read timed out"))
    with pytest.raises(GeminiError, match="timeout"):
        run(Gemini(settings, client=fake).vision_json([(b"img", "image/jpeg")], "p", Small))
    assert guards.spend.used("vision") == 1


def test_s9_other_network_error_becomes_gemini_error(settings):
    class ConnectError(Exception):
        pass

    fake = FakeGenai(ConnectError("refused"))
    with pytest.raises(GeminiError, match="ConnectError"):
        run(Gemini(settings, client=fake).edit_photo(b"img", "image/jpeg", "fix"))
