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
