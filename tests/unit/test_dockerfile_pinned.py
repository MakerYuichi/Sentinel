import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"


def test_base_image_is_fully_pinned():
    """FROM must use an exact x.y.z-distro tag, not 'slim', 'latest', or '3.11-slim'."""
    text = DOCKERFILE.read_text()
    from_lines = [l for l in text.splitlines() if l.strip().upper().startswith("FROM")]
    assert from_lines, "no FROM line in Dockerfile"
    for line in from_lines:
        image = line.split()[1]
        assert ":" in image, f"unpinned base image (no tag): {image}"
        tag = image.split(":", 1)[1]
        assert re.match(r"\d+\.\d+\.\d+-", tag), (
            f"base image tag not exact x.y.z-<distro>: {image}"
        )

def test_base_image_is_fully_pinned():
    """The FIRST FROM (the external base image) must use an exact x.y.z-distro
    tag. Subsequent FROM lines that reference a named build stage (e.g.
    'FROM runtime') are internal and need no tag — they're not external images.
    """
    text = DOCKERFILE.read_text()

    # Collect stage names defined by "FROM <image> AS <name>"
    stage_names: set[str] = set()
    for line in text.splitlines():
        m = re.match(r"\s*FROM\s+\S+\s+AS\s+(\w+)", line, re.IGNORECASE)
        if m:
            stage_names.add(m.group(1).lower())

    # External images = FROM lines not referencing a defined stage
    external_froms = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.upper().startswith("FROM"):
            continue
        parts = stripped.split()
        if len(parts) < 2:
            continue
        image = parts[1]
        if image.lower() in stage_names:
            continue  # internal stage reference, not an external image
        external_froms.append(image)

    assert external_froms, "no external FROM (base image) in Dockerfile"
    for image in external_froms:
        assert ":" in image, f"unpinned base image (no tag): {image}"
        tag = image.split(":", 1)[1]
        assert re.match(r"\d+\.\d+\.\d+-", tag), (
            f"base image tag not exact x.y.z-<distro>: {image}"
        )


def test_offline_env_present():
    text = DOCKERFILE.read_text()
    assert "HF_HUB_OFFLINE=1" in text
    assert "TRANSFORMERS_OFFLINE=1" in text
