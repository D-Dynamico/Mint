"""DEBUG_SAVE_FAILED store (§6, §11) and model-text masking."""

import json
import logging
import os
import time

from app.debug_store import RETENTION_DAYS, save_failed, warn_if_enabled
from app.pipeline.inspect import Inspection
from app.pipeline.preview import Attempt, Preview
from app.pipeline.verify import Judgement, Similarity, Verification
from app.textsafe import mask_numbers
from tests.test_inspect import BASE
from tests.test_judge import GOOD

INSPECTION = Inspection.model_validate(BASE)
WA_ID = "919800000001"


def failed_preview():
    j = Judgement.model_validate({**GOOD, "same_plate": False, "new_artifacts": ["plate MH12AB1234 added"]})
    v = Verification(False, ("same_plate", "new_artifacts"), Similarity(True, "ok", 0.9, 0.95), j)
    return Preview([Attempt(1, (b"EDIT1", "image/png"), v, 3.0), Attempt(2, None, None, 1.0)])


def test_s11_off_by_default_writes_nothing(settings, tmp_path):
    assert settings.debug_save_failed is False
    assert save_failed(b"ORIG", INSPECTION, failed_preview(), settings, root=tmp_path) is None
    assert list(tmp_path.iterdir()) == []


def test_s6_on_saves_original_attempts_and_summary(settings, tmp_path):
    s = settings.model_copy(update={"debug_save_failed": True})
    folder = save_failed(b"ORIG", INSPECTION, failed_preview(), s, root=tmp_path)
    names = sorted(p.name for p in folder.iterdir())
    assert names == ["original.jpg", "summary.json", "try1.png"]
    assert (folder / "original.jpg").read_bytes() == b"ORIG"
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert summary["attempts"][0]["failed"] == ["same_plate", "new_artifacts"]
    assert summary["attempts"][1]["image"] is False


def test_s11_no_phone_or_plate_in_saved_files(settings, tmp_path):
    s = settings.model_copy(update={"debug_save_failed": True})
    folder = save_failed(b"ORIG", INSPECTION, failed_preview(), s, root=tmp_path)
    text = (folder / "summary.json").read_text(encoding="utf-8")
    assert WA_ID not in text and WA_ID not in folder.name
    assert "MH12AB1234" not in text and "***" in text


def test_s11_old_folders_pruned(settings, tmp_path):
    old = tmp_path / "20260101-000000-abcdef"
    old.mkdir()
    stale = time.time() - (RETENTION_DAYS + 1) * 86400
    os.utime(old, (stale, stale))
    s = settings.model_copy(update={"debug_save_failed": True})
    save_failed(b"ORIG", INSPECTION, failed_preview(), s, root=tmp_path)
    assert not old.exists() and len(list(tmp_path.iterdir())) == 1


def test_s11_save_error_never_raises(settings, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    s = settings.model_copy(update={"debug_save_failed": True})
    assert save_failed(b"ORIG", INSPECTION, failed_preview(), s, root=blocker) is None  # root is a file


def test_s11_startup_warning_only_when_on(settings, caplog):
    with caplog.at_level(logging.WARNING, logger="mint.debug"):
        warn_if_enabled(settings)
        assert caplog.records == []
        warn_if_enabled(settings.model_copy(update={"debug_save_failed": True}))
    assert "DEBUG_SAVE_FAILED is ON" in caplog.text


def test_s11_mask_numbers_hides_plates_and_phones_keeps_words():
    out = mask_numbers("plate MH12AB1234 added near 919800000001, rear wheel 2 visible")
    assert "MH12AB1234" not in out and "919800000001" not in out
    assert "rear wheel 2 visible" in out  # short numbers and words untouched
