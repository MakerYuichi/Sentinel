import pytest

from sentinel.pii_mask import mask, mask_and_truncate


@pytest.mark.parametrize("raw,tag", [
    ("my PAN is ABCDE1234F ok", "<PAN>"),
    ("aadhaar 2345 6789 0123 yes", "<AADHAAR>"),
    ("aadhaar 234567890123 yes", "<AADHAAR>"),
    ("card 4111 1111 1111 1111 ok", "<CARD>"),
    ("card 4111111111111111 ok", "<CARD>"),
    ("call 9876543210 now", "<PHONE>"),
    ("call +91 9876543210 now", "<PHONE>"),
    ("call +91-9876543210 now", "<PHONE>"),
    ("mail me at a@b.co please", "<EMAIL>"),
    ("ifsc HDFC0001234 ok", "<IFSC>"),
])
def test_mask_replaces_known_pii(raw, tag):
    out = mask(raw)
    assert tag in out
    # original digits/letters of the PII are gone
    assert "ABCDE1234F" not in out
    assert "4111111111111111" not in out
    assert "9876543210" not in out
    assert "a@b.co" not in out


def test_mask_leaves_benign_text_untouched():
    s = "your loan of 5000 rupees is due tomorrow"
    assert mask(s) == s


def test_mask_is_deterministic():
    s = "PAN ABCDE1234F, phone 9876543210"
    assert mask(s) == mask(s)


def test_mask_and_truncate_caps_length():
    s = "phone 9876543210 " + "x" * 500
    out = mask_and_truncate(s, max_len=50)
    assert len(out) <= 50


def test_mask_and_truncate_default_cap_is_200():
    out = mask_and_truncate("x" * 500)
    assert len(out) == 200


def test_aadhaar_not_matched_as_phone_prefix():
    # 1234 5678 9012 should be AADHAAR, not PHONE + residual
    out = mask("id 2345 6789 0123")
    assert "<AADHAAR>" in out
    assert "<PHONE>" not in out
