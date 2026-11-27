"""Webhook signature check, X-Hub-Signature-256 (§3.2)."""

import hashlib
import hmac

_PREFIX = "sha256="


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """True only if `header` is a valid HMAC-SHA256 of the raw body bytes (§3.2).

    Must be called on the exact bytes Meta sent, before any JSON parsing.
    Uses a constant-time compare.
    """
    if not header or not header.startswith(_PREFIX) or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len(_PREFIX):].strip().lower())
