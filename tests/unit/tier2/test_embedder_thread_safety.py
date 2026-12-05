"""Thread-safety tests for the embedder.

The lock discipline in embedder.py is the load-bearing piece. These tests
exercise it under contention.
"""

import threading

import numpy as np
import pytest

from sentinel.tier2 import embedder


def test_concurrent_cache_writes_same_key():
    """Many threads writing the same text to a small cache. No exception."""
    original = embedder._TURN_CACHE_MAX
    embedder._TURN_CACHE_MAX = 3
    embedder.reset_caches()
    try:
        vec = embedder.embed_batch(["hello world"])[0]
        def write():
            for _ in range(50):
                embedder._cache_turn("hello world", vec)
        threads = [threading.Thread(target=write) for _ in range(10)]
        for t in threads: t.start()
        for t in threads: t.join()
        assert len(embedder._TURN_CACHE) == 1
    finally:
        embedder._TURN_CACHE_MAX = original
        embedder.reset_caches()


def test_concurrent_evictions_safe():
    """Tiny cache, many threads reading/writing overlapping keys. No crash,
    every returned vector matches the freshly-computed one."""
    original = embedder._TURN_CACHE_MAX
    embedder._TURN_CACHE_MAX = 2
    embedder.reset_caches()
    try:
        texts = ["a", "b", "c", "d", "e"]
        reference = {t: embedder.embed_batch([t])[0] for t in texts}

        errors: list[Exception] = []

        def worker(seed: int):
            try:
                for i in range(50):
                    text = texts[(seed + i) % len(texts)]
                    vec = embedder.embed_turn(text)
                    np.testing.assert_array_equal(vec, reference[text])
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(s,)) for s in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        assert not errors, f"thread errors: {errors[:3]}"
    finally:
        embedder._TURN_CACHE_MAX = original
        embedder.reset_caches()
