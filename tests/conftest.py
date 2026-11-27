"""Shared test setup. No network, no real .env (tests use fixed fake settings)."""

import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
APP_SECRET = "test-app-secret"
VERIFY_TOKEN = "test-verify-token"
PHONE_NUMBER_ID = "100000000000001"  # matches fixtures/webhooks/*


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        wa_token="test-token",
        wa_phone_number_id=PHONE_NUMBER_ID,
        wa_app_secret=APP_SECRET,
        wa_verify_token=VERIFY_TOKEN,
        graph_api_version="v25.0",
        gemini_api_key="test-gemini-key",
        vision_model="test-vision-model",
        image_model="test-image-model",
    )


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    """Record scheduled background jobs instead of running them (no network).

    Also resets the in-memory guards between tests (§8).
    """
    from app import worker
    from app.guards import dedupe, rate_limit, spend, user_lock
    from app.recent import recent

    def reset():
        recent.clear()
        dedupe.clear()
        spend.reset()
        user_lock.clear()
        rate_limit.clear()

    reset()
    calls = []

    async def fake_handle(msg, settings, client=None, gemini=None):
        calls.append(msg)

    monkeypatch.setattr(worker, "handle_message", fake_handle)
    yield calls
    reset()


@pytest.fixture
def client(settings):
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def load_webhook(name: str):
    return json.loads((FIXTURES / "webhooks" / name).read_text())


def sign(raw: bytes, secret: str = APP_SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def post_signed(client: TestClient, payload) -> "object":
    raw = json.dumps(payload).encode()
    return client.post(
        "/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(raw)},
    )
