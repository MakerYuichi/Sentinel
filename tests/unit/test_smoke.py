import sys


def test_smoke():
    """Phase 0 gate: the test runner works inside Docker, offline."""
    assert True


def test_python_version():
    """Pinned to 3.11.x in the Dockerfile — keeps the lockfile hashes valid."""
    assert sys.version_info[:2] == (3, 11)
