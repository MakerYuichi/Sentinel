#!/usr/bin/env bash
# Sentinel dev wrapper — Docker-only, no host Python.
#
# Usage:
#   ./dev.sh build            # build sentinel:dev image
#   ./dev.sh test             # run pytest inside the image (the gate)
#   ./dev.sh shell            # interactive bash inside the image
#   ./dev.sh lock             # regenerate requirements.lock in a throwaway container
#   ./dev.sh gate             # build + test (what CI/grader runs)
#   ./dev.sh clean            # remove sentinel:dev image + __pycache__
#   ./dev.sh run              # Phase 4 placeholder (end-to-end audit)
#   ./dev.sh bench            # Phase 6 placeholder (burst benchmark)
#
# Anything else is passed through to `docker run --rm sentinel:dev <args>`.
# Example:  ./dev.sh python -m pytest tests/unit/test_schema.py -v

set -euo pipefail

IMAGE="${SENTINEL_IMAGE:-sentinel:dev}"
BASE_IMAGE="python:3.11.9-slim-bookworm"

# All commands assume CWD is the repo root.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

# Friendly error if Docker isn't running.
if ! docker info >/dev/null 2>&1; then
  echo "ERROR: Docker is not running. Start Docker Desktop and retry." >&2
  exit 1
fi

cmd="${1:-help}"

case "$cmd" in
  build)
    docker build -t "$IMAGE" .
    ;;

  test)
    shift
    docker run --rm -t "$IMAGE" \
      pytest -v --tb=short --color=yes "$@"
    ;;

  gate)
    if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
      ./dev.sh build
    fi
    ./dev.sh test
    ;;

  shell)
    docker run --rm -it -v "$REPO_ROOT":/app -w /app "$IMAGE" bash
    ;;

  lock)
    docker run --rm -v "$REPO_ROOT":/app -w /app "$BASE_IMAGE" \
      sh -c "pip install --quiet --no-cache-dir pip-tools && \
             pip-compile --generate-hashes --output-file=requirements.lock requirements.in"
    ;;

  run)
    echo "dev.sh run: implemented in Phase 4 (vertical slice end-to-end)" >&2
    exit 1
    ;;

  bench)
    echo "dev.sh bench: implemented in Phase 6 (burst benchmark)" >&2
    exit 1
    ;;

  clean)
    docker rmi -f "$IMAGE" 2>/dev/null || true
    find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
    ;;

  help|-h|--help)
    sed -n '2,20p' "$0" | sed 's/^# \?//'
    ;;

  *)
    # Pass-through: e.g. ./dev.sh python -m pytest tests/unit/test_schema.py -v
    docker run --rm -v "$REPO_ROOT":/app -w /app "$IMAGE" "$@"
    ;;
esac
