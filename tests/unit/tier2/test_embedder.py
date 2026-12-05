"""Tests for the Tier 2 embedder."""

import numpy as np
import pytest

from sentinel.tier2.embedder import (
    EMBED_DIM,
    MODEL_NAME,
    bank_matrix,
    embed_batch,
    embed_turn,
    reset_caches,
)


@pytest.fixture(autouse=True)
def clean_caches():
    reset_caches()
    yield
    reset_caches()


def test_model_is_supported():
    """The pinned model must be in fastembed's supported list."""
    from fastembed import TextEmbedding
    supported = TextEmbedding.list_supported_models()
    # Each entry is a dict; check the model name field (fastembed API
    # currently uses 'model' key; if the schema changes, this test fails
    # loudly, which is correct — the pin is invalid).
    names = [m.get("model") for m in supported]
    assert MODEL_NAME in names, (
        f"{MODEL_NAME} not in fastembed supported models: "
        f"{sorted(n for n in names if n)[:5]}..."
    )


def test_embedding_shape():
    vecs = embed_batch(["hello world", "another test"])
    assert vecs.shape == (2, EMBED_DIM)
    assert vecs.dtype == np.float32


def test_empty_batch():
    vecs = embed_batch([])
    assert vecs.shape == (0, EMBED_DIM)


def test_norms_are_one():
    """L2-normalization must hold — cosine similarity = dot product."""
    vecs = embed_batch(["hello", "this is a longer test sentence about loans"])
    norms = np.linalg.norm(vecs, axis=1)
    np.testing.assert_allclose(norms, 1.0, atol=1e-5)


def test_deterministic_across_runs():
    """Same input → byte-identical output, run to run."""
    text = "the customer said they would pay tomorrow"
    v1 = embed_batch([text])
    v2 = embed_batch([text])
    np.testing.assert_array_equal(v1, v2)


def test_different_texts_differ():
    v = embed_batch(["the loan is approved", "shame on you"])
    assert not np.array_equal(v[0], v[1])


def test_bank_matrix_cached():
    examples = ("first example", "second example")
    a = bank_matrix("TEST-RULE", examples)
    b = bank_matrix("TEST-RULE", examples)
    assert a is b  # same object — cached


def test_embed_turn_cached():
    text = "one specific turn text"
    a = embed_turn(text)
    b = embed_turn(text)
    assert a is b
