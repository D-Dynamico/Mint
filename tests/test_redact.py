"""§11 log redaction."""

import logging

import pytest

from app.redact import StripQueryFilter, install_log_redaction, mask_phone


def test_s11_mask_phone_keeps_last_4():
    assert mask_phone("919800000001") == "***0001"
    assert mask_phone(None) == "***"


def test_s11_access_log_drops_verify_token():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:0", "GET", "/webhook?hub.mode=subscribe&hub.verify_token=SECRET&hub.challenge=1", "1.1", 200),
        None,
    )
    StripQueryFilter().filter(record)
    msg = record.getMessage()
    assert "SECRET" not in msg and "verify_token" not in msg
    assert '"GET /webhook HTTP/1.1" 200' in msg


def test_s11_httpx_request_urls_not_logged():
    import app.main  # noqa: F401  installs redaction on import
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)


@pytest.mark.parametrize("name", ["httpx", "httpcore", "httpx2", "google_genai"])
def test_s11_sdk_http_loggers_quiet(name):
    install_log_redaction()
    assert not logging.getLogger(name).isEnabledFor(logging.INFO)
