"""Log redaction helpers (§11). Never log full phone numbers, tokens or media URLs."""

import logging


class StripQueryFilter(logging.Filter):
    """Drop query strings from uvicorn access logs (§11).

    Meta's verify handshake (§3.1) puts `hub.verify_token` in the URL, and
    uvicorn logs the full path by default.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


def install_log_redaction() -> None:
    # httpx logs every request URL at INFO, including signed media download
    # URLs (§3.3). Keep only its warnings and errors.
    # The Gemini SDK uses its own copy, httpx2, plus chatty google_genai INFO
    # lines (seen in the live log 2026-11-27). Same rule: request lines stay out.
    for name in ("httpx", "httpcore", "httpx2", "httpcore2", "google_genai"):
        logging.getLogger(name).setLevel(logging.WARNING)

    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, StripQueryFilter) for f in access.filters):
        access.addFilter(StripQueryFilter())


def mask_phone(wa_id: str | None) -> str:
    """Keep only the last 4 digits: '919876543210' -> '***3210'."""
    if not wa_id:
        return "***"
    return "***" + wa_id[-4:]
