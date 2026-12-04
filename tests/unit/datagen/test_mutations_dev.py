"""Unit tests for the dev mutation tables.

Shape and behavior only. Dev's sources-in-text tests belong in
test_templates_dev.py (Commit B) because they need DEV_TEMPLATES.
"""

from sentinel.datagen.mutations import _DISFLUENCY_PREFIXES as GOLDEN_PREFIXES
from sentinel.datagen.mutations import mutate
from sentinel.datagen.mutations_dev import (
    DEV_ASR_SUBSTITUTIONS, DEV_DISFLUENCY_PREFIXES, DEV_PARAPHRASE_MAP,
)


def test_dev_paraphrase_map_shape():
    assert len(DEV_PARAPHRASE_MAP) >= 10
    for k, v in DEV_PARAPHRASE_MAP.items():
        assert isinstance(k, str) and isinstance(v, str)
        assert k != v


def test_dev_asr_substitutions_symmetric():
    for k, v in DEV_ASR_SUBSTITUTIONS.items():
        assert v in DEV_ASR_SUBSTITUTIONS, f"missing reverse for {k!r}"
        assert DEV_ASR_SUBSTITUTIONS[v] == k


def test_dev_disfluency_prefixes_disjoint_from_golden():
    assert not (set(DEV_DISFLUENCY_PREFIXES) & set(GOLDEN_PREFIXES))


def test_mutate_disfluency_kwarg_changes_output():
    """Calling mutate() with disfluency_prefixes should produce different
    text than the default. Needs a Call; construct one inline."""
    from sentinel.schema import Call, Turn
    call = Call(
        call_id="c_test",
        started_at="2026-12-03T10:00:00+05:30",
        customer_tz="Asia/Kolkata",
        language="en",
        turns=[Turn(idx=0, speaker="agent", start=0.0, end=1.0,
                    text="the balance is due", asr_conf=0.95)],
    )
    default_out, _, _ = mutate(
        call, base_seed=0, template_id="t", variant="violating", family="disfluency",
    )
    custom_out, _, _ = mutate(
        call, base_seed=0, template_id="t", variant="violating", family="disfluency",
        disfluency_prefixes=DEV_DISFLUENCY_PREFIXES,
    )
    assert default_out.turns[0].text != custom_out.turns[0].text
    assert any(custom_out.turns[0].text.startswith(p) for p in DEV_DISFLUENCY_PREFIXES)


def test_mutate_disfluency_none_uses_golden_default():
    """disfluency_prefixes=None → golden's set, so output matches the
    pre-kwarg behavior."""
    from sentinel.schema import Call, Turn
    call = Call(
        call_id="c_test",
        started_at="2026-12-03T10:00:00+05:30",
        customer_tz="Asia/Kolkata",
        language="en",
        turns=[Turn(idx=0, speaker="agent", start=0.0, end=1.0,
                    text="the balance is due", asr_conf=0.95)],
    )
    out, _, _ = mutate(
        call, base_seed=0, template_id="t", variant="violating", family="disfluency",
    )
    assert any(out.turns[0].text.startswith(p) for p in GOLDEN_PREFIXES)
