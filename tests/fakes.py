"""Fake google-genai client for unit tests (no network, no billing)."""

from types import SimpleNamespace


class FakeGenai:
    """Mimics `client.aio.models.generate_content`. Queue responses or exceptions."""

    def __init__(self, *responses):
        self.queue = list(responses)
        self.calls = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate))

    async def _generate(self, *, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        item = self.queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def text_response(text: str):
    return SimpleNamespace(text=text, candidates=[])


def image_response(data: bytes, mime: str = "image/png"):
    part = SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type=mime), text=None)
    return SimpleNamespace(text=None, candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]), finish_reason="STOP")])


def no_image_response(reason: str = "IMAGE_SAFETY"):
    part = SimpleNamespace(inline_data=None, text="I can't edit this image.")
    return SimpleNamespace(text="I can't edit this image.", candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]), finish_reason=reason)])
