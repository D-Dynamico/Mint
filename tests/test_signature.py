"""§3.2 signature check."""

from app.whatsapp.signature import verify_signature
from tests.conftest import APP_SECRET, sign

BODY = b'{"object":"whatsapp_business_account","entry":[]}'


def test_s3_2_valid_signature_passes():
    assert verify_signature(BODY, sign(BODY), APP_SECRET)


def test_s3_2_tampered_body_fails():
    assert not verify_signature(BODY + b" ", sign(BODY), APP_SECRET)


def test_s3_2_wrong_secret_fails():
    assert not verify_signature(BODY, sign(BODY, "other-secret"), APP_SECRET)


def test_s3_2_missing_header_fails():
    assert not verify_signature(BODY, None, APP_SECRET)
    assert not verify_signature(BODY, "", APP_SECRET)


def test_s3_2_header_without_prefix_fails():
    assert not verify_signature(BODY, sign(BODY).removeprefix("sha256="), APP_SECRET)


def test_s3_2_empty_secret_fails():
    assert not verify_signature(BODY, sign(BODY, ""), "")
