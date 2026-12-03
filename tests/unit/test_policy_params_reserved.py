from sentinel.policy import RESERVED_PARAM_MODELS


def test_reserved_param_models_is_empty_after_phase_2():
    """After Phase 2, every planned detector has been implemented and promoted
    to PARAM_MODELS. RESERVED should be empty.

    When a future phase adds a new planned detector, it starts in RESERVED and
    this test fails until it's promoted. That's the signal that the promotion
    step was forgotten.
    """
    assert RESERVED_PARAM_MODELS == {}, (
        f"RESERVED_PARAM_MODELS is not empty: {sorted(RESERVED_PARAM_MODELS)}. "
        f"Promote these to PARAM_MODELS or remove the stale entries."
    )
