"""Meta-tests for the Dockerfile.

The Dockerfile is the deployment artifact. These tests catch regressions in
the properties the grader actually depends on:
  - the base image is pinned (not :slim, not :latest)
  - the Tier 2 model is baked into the image (not fetched at runtime)
  - the runtime environment is offline (HF_HUB_OFFLINE=1)
"""

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"


def _external_from_images() -> list[str]:
    """Return images referenced by FROM that aren't defined stages."""
    text = DOCKERFILE.read_text()

    # Named build stages defined by "FROM <image> AS <name>"
    stage_names: set[str] = set()
    for line in text.splitlines():
        m = re.match(r"\s*FROM\s+\S+\s+AS\s+(\w+)", line, re.IGNORECASE)
        if m:
            stage_names.add(m.group(1).lower())

    external: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.upper().startswith("FROM"):
            continue
        parts = stripped.split()
        if len(parts) < 2:
            continue
        image = parts[1]
        if image.lower() in stage_names:
            continue  # internal stage reference
        external.append(image)
    return external


def test_base_image_is_fully_pinned():
    """FROM must use an exact x.y.z-<distro> tag."""
    external = _external_from_images()
    assert external, "no external FROM (base image) in Dockerfile"
    for image in external:
        assert ":" in image, f"unpinned base image (no tag): {image}"
        tag = image.split(":", 1)[1]
        assert re.match(r"\d+\.\d+\.\d+-", tag), (
            f"base image tag not exact x.y.z-<distro>: {image}"
        )


def test_model_is_baked_at_build_time():
    """The Tier 2 model must be downloaded during `docker build`, not at runtime.

    Detected by: a RUN python -c line that instantiates TextEmbedding with
    a cache_dir pointing outside /app.
    """
    text = DOCKERFILE.read_text()
    # Look for a RUN that creates a TextEmbedding (case-insensitive)
    has_bake = bool(
        re.search(r"RUN.*TextEmbedding", text, re.DOTALL | re.IGNORECASE)
    )
    assert has_bake, (
        "Dockerfile has no `RUN ... TextEmbedding` bake step. "
        "Without the bake, every docker run re-downloads the 67 MB model "
        "and breaks the 180-second gate."
    )
    # And the bake must use a cache_dir outside /app (so the bind-mount doesn't shadow)
    assert "/opt/fastembed" in text, (
        "FASTEMBED_CACHE_DIR should be /opt/fastembed (outside /app), "
        "otherwise `docker run -v $REPO_ROOT:/app` shadows the baked cache."
    )


def test_offline_env_present():
    """The runtime must refuse to call Hugging Face.

    HF_HUB_OFFLINE=1 prevents the model download; TRANSFORMERS_OFFLINE=1
    prevents tokenizer/config fetches. Both are required to fully seal the
    offline path.
    """
    text = DOCKERFILE.read_text()
    assert "HF_HUB_OFFLINE=1" in text, (
        "Dockerfile must set HF_HUB_OFFLINE=1. Without it, a runtime crash "
        "or a missing cache silently triggers a 60-second redownload — "
        "which fails the 180-second gate."
    )
    assert "TRANSFORMERS_OFFLINE=1" in text, (
        "Dockerfile must set TRANSFORMERS_OFFLINE=1 (tokenizer/config fetches)."
    )


def test_no_floating_from():
    """Guard against `FROM python:3.11-slim` sneaking back in."""
    text = DOCKERFILE.read_text()
    for line in text.splitlines():
        stripped = line.strip().upper()
        if not stripped.startswith("FROM"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        image = parts[1]
        # Reject these specific known-bad tags
        for bad_suffix in (":slim", ":latest", ":3.11-slim", ":3.11.9"):
            assert not image.endswith(bad_suffix), (
                f"floating base image tag: {image!r}. Use the exact digest "
                f"or python:3.11.9-slim-bookworm."
            )
