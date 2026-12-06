"""Tier 2 embedding loader.

Uses fastembed (ONNX, no torch). The model is BAAI/bge-small-en-v1.5.
One ONNX session is kept per calling thread (see _MODELS below), so
asyncio.to_thread workers get real parallel inference. Bank matrices are
cached per rule. Turn embeddings are cached with a
bounded LRU (bounded so memory doesn't grow unbounded on long-running
processes; in the CLI, the process exits after one run anyway, but Phase 6
may keep it alive).

Determinism: ONNX CPU inference is deterministic. A test runs the same text
10 times and asserts byte-identical output.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding


MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384
CACHE_DIR = Path(os.environ.get("FASTEMBED_CACHE_DIR", "/opt/fastembed"))

# Bound: in the CLI, 1100 calls × ~5 agent turns = 5500 embeddings, which fit
# easily. The bound is for long-running processes (Phase 6 workers); 50k is
# ~200MB at float32 × 384, well within budget.
_TURN_CACHE_MAX = 50_000


# Locks: asyncio.to_thread workers call embed_batch concurrently.
#
# _MODELS holds one ONNX session PER THREAD. A single shared session plus a
# global lock serializes all inference — with real worker threads that
# produced a lock convoy: queued calls exceeded the breaker's 2s slow
# threshold and Tier 2 got skipped (observed in the worker-scaling burst).
# Per-thread sessions let N workers run N inferences in parallel; each
# session is used by exactly one thread, so no inference lock is needed.
# Cost: ~90MB per session, bounded by worker count in practice.
#
# _MODELS_LOCK guards the dict itself (get-or-create), not inference.
# _TURN_LOCK guards the LRU cache. Under concurrent access, an unlocked
# OrderedDict can raise KeyError on popitem racing with __getitem__.
_MODELS: dict[int, TextEmbedding] = {}
_MODELS_LOCK = threading.Lock()
_TURN_LOCK = threading.Lock()


def _model() -> TextEmbedding:
    """Return this thread's ONNX session, creating it on first use."""
    tid = threading.get_ident()
    with _MODELS_LOCK:
        m = _MODELS.get(tid)
        if m is None:
            m = TextEmbedding(
                model_name=MODEL_NAME,
                cache_dir=str(CACHE_DIR),
                threads=1,
            )
            _MODELS[tid] = m
        return m


def embed_batch(texts: list[str]) -> np.ndarray:
    """Return shape (n, 384) float32 array. Deterministic on ONNX CPU.

    Empty input returns shape (0, 384). fastembed's .embed() is a generator;
    we materialize it into a numpy array once.
    """
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)
    vectors = list(_model().embed(texts))
    arr = np.asarray(vectors, dtype=np.float32)
    # L2-normalize: fastembed already returns normalized vectors for
    # MiniLM-L6-v2, but we normalize explicitly so cosine similarity is a
    # plain dot product and norms are guaranteed 1.0 (asserted by a test).
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0  # defensive: zero vectors would divide-by-zero
    return arr / norms


# ---------------------------------------------------------------------------
# Per-rule bank matrix cache
# ---------------------------------------------------------------------------

_BANK_CACHE: dict[str, np.ndarray] = {}


def bank_matrix(rule_id: str, examples: tuple[str, ...]) -> np.ndarray:
    """Precompute and cache the bank's embedding matrix for one rule.

    Shape (n_examples, 384). Called once per rule per process.
    """
    if rule_id not in _BANK_CACHE:
        _BANK_CACHE[rule_id] = embed_batch(list(examples))
    return _BANK_CACHE[rule_id]


# ---------------------------------------------------------------------------
# Bounded turn cache
# ---------------------------------------------------------------------------

_TURN_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()


def _cache_turn(text: str, vec: np.ndarray) -> None:
    """Insert into the LRU cache. If full, evict the least-recently-used.

    Thread-safe: concurrent _cache_turn and _get_cached calls are serialized
    by _TURN_LOCK. Phase 6's multi-worker pipeline is the caller that needs
    this — see AI_LOG 055.
    """
    with _TURN_LOCK:
        if text in _TURN_CACHE:
            _TURN_CACHE.move_to_end(text)
            return
        _TURN_CACHE[text] = vec
        if len(_TURN_CACHE) > _TURN_CACHE_MAX:
            _TURN_CACHE.popitem(last=False)


def _get_cached(text: str) -> np.ndarray | None:
    """Return the cached vector for *text*, or None if not cached.

    Touches LRU position on hit. Thread-safe under _TURN_LOCK.
    """
    with _TURN_LOCK:
        if text in _TURN_CACHE:
            _TURN_CACHE.move_to_end(text)
            return _TURN_CACHE[text]
        return None


def embed_turn(text: str) -> np.ndarray:
    """Embed one turn (shape (384,)). Cached. Uses _get_cached/_cache_turn,
    not the dict directly, so LRU eviction is honored and locking is correct.
    """
    cached = _get_cached(text)
    if cached is not None:
        return cached
    vec = embed_batch([text])[0]
    _cache_turn(text, vec)
    return vec


def reset_caches() -> None:
    """Test-only: reset model + bank + turn caches between tests."""
    _MODELS.clear()
    _BANK_CACHE.clear()
    _TURN_CACHE.clear()
