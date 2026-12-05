"""Fuzz: ingest() never raises on arbitrary input."""

from hypothesis import given, strategies as st, settings
from sentinel.ingest import Accepted, Rejected, ingest


@given(raw=st.one_of(
    st.none(),
    st.integers(),
    st.text(),
    st.binary(),
    st.lists(st.integers()),
    st.dictionaries(st.text(), st.one_of(st.text(), st.integers(), st.none())),
))
@settings(max_examples=200)
def test_ingest_returns_result_not_exception(raw):
    result = ingest(raw)
    assert isinstance(result, (Accepted, Rejected))
