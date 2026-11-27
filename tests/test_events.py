"""§3.5 event filtering and §9 photo-as-document handling."""

import copy

from app.whatsapp.events import extract_messages
from tests.conftest import PHONE_NUMBER_ID, load_webhook


def _one(name):
    msgs = extract_messages(load_webhook(name), PHONE_NUMBER_ID)
    assert len(msgs) == 1
    return msgs[0]


def test_s3_5_status_update_ignored():
    assert extract_messages(load_webhook("status_update.json"), PHONE_NUMBER_ID) == []


def test_s3_5_other_object_ignored():
    payload = load_webhook("text_message.json")
    payload["object"] = "page"
    assert extract_messages(payload, PHONE_NUMBER_ID) == []


def test_s3_5_other_phone_number_id_ignored():
    assert extract_messages(load_webhook("image_message.json"), "999") == []


def test_s3_5_malformed_payload_ignored():
    assert extract_messages({}, PHONE_NUMBER_ID) == []
    assert extract_messages({"object": "whatsapp_business_account", "entry": None}, PHONE_NUMBER_ID) == []


def test_s3_5_message_missing_id_ignored():
    payload = copy.deepcopy(load_webhook("text_message.json"))
    del payload["entry"][0]["changes"][0]["value"]["messages"][0]["id"]
    assert extract_messages(payload, PHONE_NUMBER_ID) == []


def test_s3_3_image_message_is_photo():
    m = _one("image_message.json")
    assert m.is_photo and m.media_id == "900000000000001" and m.id == "wamid.IMG1"


def test_s9_image_sent_as_document_is_photo():
    m = _one("image_document.json")
    assert m.type == "document" and m.is_photo and m.media_id == "900000000000002"


def test_s9_pdf_document_not_photo():
    assert not _one("pdf_document.json").is_photo


def test_s9_text_not_photo():
    assert not _one("text_message.json").is_photo


def test_s9_sticker_not_photo():
    assert not _one("sticker.json").is_photo


def test_s3_5_burst_arrives_as_separate_events():
    events = load_webhook("burst_3_images.json")
    ids = [extract_messages(e, PHONE_NUMBER_ID)[0].id for e in events]
    assert ids == ["wamid.BURST1", "wamid.BURST2", "wamid.BURST3"]
