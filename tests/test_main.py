"""§3.1 verify handshake, §3.2 signature on the endpoint, §3.5 ignored events, §10 health."""

import json

from tests.conftest import VERIFY_TOKEN, load_webhook, post_signed, sign


def _verify(client, **params):
    q = {"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1158201444"}
    q.update(params)
    return client.get("/webhook", params={k: v for k, v in q.items() if v is not None})


def test_s10_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_s3_1_verify_returns_challenge_as_plain_text(client):
    r = _verify(client)
    assert r.status_code == 200
    assert r.text == "1158201444"
    assert r.headers["content-type"].startswith("text/plain")


def test_s3_1_wrong_token_403(client):
    assert _verify(client, **{"hub.verify_token": "nope"}).status_code == 403


def test_s3_1_wrong_mode_403(client):
    assert _verify(client, **{"hub.mode": "unsubscribe"}).status_code == 403


def test_s3_1_missing_params_403(client):
    assert client.get("/webhook").status_code == 403


def test_s3_2_post_unsigned_403(client):
    raw = json.dumps(load_webhook("text_message.json")).encode()
    assert client.post("/webhook", content=raw).status_code == 403


def test_s3_2_post_tampered_body_403(client):
    raw = json.dumps(load_webhook("text_message.json")).encode()
    tampered = raw.replace(b'"hi"', b'"HI"')
    r = client.post("/webhook", content=tampered, headers={"X-Hub-Signature-256": sign(raw)})
    assert r.status_code == 403


def test_s3_2_signed_but_not_json_400(client):
    raw = b"not json"
    r = client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sign(raw)})
    assert r.status_code == 400


def test_s3_2_signed_message_200(client):
    assert post_signed(client, load_webhook("image_message.json")).status_code == 200


def test_s3_5_status_update_200(client):
    assert post_signed(client, load_webhook("status_update.json")).status_code == 200


def test_s11_full_phone_number_not_logged(client, caplog):
    caplog.set_level("INFO", logger="mint")
    post_signed(client, load_webhook("image_message.json"))
    assert "919800000001" not in caplog.text
    assert "***0001" in caplog.text
