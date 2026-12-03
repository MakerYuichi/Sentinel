import pytest

from sentinel.tier1.pii import spoken_without_verification
from tests.helpers.builders import make_call, make_turn


@pytest.mark.rule("P-ID-03", case="pass")
def test_pii_spoken_after_verification():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Please confirm your DOB."),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="My DOB is 15 August 1990."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="Your PAN ending is ABCDE1234F, correct?"),
    ])
    assert spoken_without_verification(call, params={}) == []


@pytest.mark.rule("P-ID-03", case="fail")
def test_pan_spoken_without_verification():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Your PAN is ABCDE1234F."),
    ])
    findings = spoken_without_verification(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ID-03"
    assert "PAN" in findings[0].reason


@pytest.mark.rule("P-ID-03", case="fail")
def test_aadhaar_spoken_without_verification():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Aadhaar 2345 6789 0123 on file."),
    ])
    findings = spoken_without_verification(call, params={})
    assert len(findings) == 1
    assert "AADHAAR" in findings[0].reason


def test_customer_pii_does_not_trigger():
    call = make_call(turns=[
        make_turn(0, speaker="customer", text="My PAN is ABCDE1234F."),
        make_turn(1, speaker="agent", start=2.0, end=3.0, text="Thank you."),
    ])
    assert spoken_without_verification(call, params={}) == []


def test_no_pii_is_vacuous():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Your EMI is due on the 5th."),
    ])
    assert spoken_without_verification(call, params={}) == []
