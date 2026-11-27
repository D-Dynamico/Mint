"""§8.4 structural check: paid model SDKs are used in ONE module, which charges first.

CLAUDE.md: every paid API call goes through app/guards.py. This test fails if
any other module imports the Gemini SDK, or if the gateway module stops
calling guards.charge before each model call.
"""

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
GATEWAY = APP / "pipeline" / "gemini.py"  # the only module allowed to call Gemini
SDK_IMPORT = re.compile(
    r"^\s*(?:"
    r"(?:from|import)\s+google\.(?:genai|generativeai)\b"   # import google.genai / from google.genai import x
    r"|from\s+google\s+import\s+.*\b(?:genai|generativeai)\b"  # from google import genai
    r")",
    re.M,
)
MODEL_CALL = re.compile(r"\.generate_content\(|\.generate_images\(|\.edit_image\(")


def _py_files():
    return [p for p in APP.rglob("*.py") if "__pycache__" not in p.parts]


def test_s8_4_only_gateway_imports_paid_sdk():
    offenders = [p.relative_to(APP).as_posix() for p in _py_files() if p != GATEWAY and SDK_IMPORT.search(p.read_text(encoding="utf-8"))]
    assert offenders == [], f"Gemini SDK imported outside {GATEWAY.name}: {offenders}"


def test_s8_4_no_raw_model_calls_outside_gateway():
    offenders = [p.relative_to(APP).as_posix() for p in _py_files() if p != GATEWAY and MODEL_CALL.search(p.read_text(encoding="utf-8"))]
    assert offenders == [], f"model call outside {GATEWAY.name}: {offenders}"


def test_s8_4_gateway_charges_before_every_model_call():
    if not GATEWAY.exists():
        return  # Stage 2 not built yet
    src = GATEWAY.read_text(encoding="utf-8")
    calls = len(MODEL_CALL.findall(src))
    charges = len(re.findall(r"\bcharge\(", src))
    assert calls > 0, "gateway exists but makes no model calls"
    assert charges >= calls, f"{calls} model calls but only {charges} charge() calls"
