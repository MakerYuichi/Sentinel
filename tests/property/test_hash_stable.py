"""Property: content hash is stable under dict key reordering.

content_hash_of_raw canonicalizes via json.dumps(sort_keys=True), so two
dicts with the same content but different insertion order hash identically.
"""

from hypothesis import given, strategies as st
from sentinel.ingest import content_hash_of_raw


@given(kv=st.dictionaries(
    st.text(min_size=1, max_size=10),
    st.one_of(st.text(max_size=20), st.integers(), st.none()),
    min_size=1, max_size=5,
))
def test_raw_hash_stable_under_key_reorder(kv):
    # dict preserves insertion order; a reversed copy is the "different order"
    reversed_kv = dict(reversed(list(kv.items())))
    h1 = content_hash_of_raw(kv)
    h2 = content_hash_of_raw(reversed_kv)
    assert h1 == h2, f"hash changed on key reorder: {h1} != {h2}"
