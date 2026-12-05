#!/usr/bin/env bash
# Sentinel dev wrapper — Docker-only, no host Python.
#
# Usage:
#   ./dev.sh build            # build sentinel:dev image (pinned, linux/amd64)
#   ./dev.sh test             # run pytest against the *baked* image
#   ./dev.sh test-cold        # verify the baked Tier 2 model loads with --network none
#   ./dev.sh dtest            # run pytest against *bind-mounted* source (dev loop)
#   ./dev.sh shell            # interactive bash inside the image
#   ./dev.sh lock             # regenerate requirements.lock (pinned pip-tools)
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
SENTINEL_PLATFORM="${SENTINEL_PLATFORM:-linux/amd64}"
SENTINEL_PIP_VERSION="${SENTINEL_PIP_VERSION:-24.3.1}"
PIP_TOOLS_VERSION="${PIP_TOOLS_VERSION:-7.4.1}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

cmd="${1:-help}"

if [ "$cmd" = "help" ] || [ "$cmd" = "-h" ] || [ "$cmd" = "--help" ]; then
  sed -n '2,16p' "$0" | sed 's/^# \?//'
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  echo "ERROR: Docker is not running. Start Docker Desktop and retry." >&2
  exit 1
fi

case "$cmd" in
  build)
    docker build --platform "$SENTINEL_PLATFORM" -t "$IMAGE" .
    ;;


  dtest)
    shift
    if [ -t 0 ]; then
      docker run --rm -t -e PYTHONHASHSEED=0 -v "$REPO_ROOT":/app -w /app "$IMAGE" pytest "$@"
    else
      docker run --rm -e PYTHONHASHSEED=0 -v "$REPO_ROOT":/app -w /app "$IMAGE" pytest "$@"
    fi
    ;;

  gate)
    ./dev.sh build
    ./dev.sh test
    ;;

  shell)
    docker run --rm -it -v "$REPO_ROOT":/app -w /app "$IMAGE" bash
    ;;

  lock)
    mkdir -p .pip-cache
    docker run --rm \
      --user "$(id -u):$(id -g)" \
      --platform "$SENTINEL_PLATFORM" \
      -e PYTHONPATH=/tmp/pip-tools \
      -e HOME=/tmp \
      -v "$REPO_ROOT":/app -w /app \
      -v "$REPO_ROOT/.pip-cache":/pip-cache \
      "$BASE_IMAGE" \
      sh -c "pip install --quiet --no-cache-dir --target=/tmp/pip-tools \
               'pip==${SENTINEL_PIP_VERSION}' 'pip-tools==${PIP_TOOLS_VERSION}' && \
             python -m piptools compile --generate-hashes -v \
               --cache-dir /pip-cache \
               --pip-args='--retries 10 --timeout 300' \
               --output-file=requirements.lock requirements.in"
    ;;

  run)
    "$0" build
    echo "== make run: metrics + throughput, wall-clock gated at 180s =="
    start=$(date +%s)
    if ! docker run --rm sentinel:dev; then
        echo "run: failed" >&2; exit 1
    fi
    end=$(date +%s)
    elapsed=$(( end - start ))
    if [ "$elapsed" -gt 180 ]; then
        echo "run: exceeded 180s gate (${elapsed}s)" >&2; exit 1
    fi
    echo "OK (${elapsed}s)"
    ;;

  bench)
    shift
    "$0" build
    if [ "${1:-ablation}" = "ablation" ]; then
      docker run --rm -e PYTHONHASHSEED=0 \
        -v "$REPO_ROOT":/app -w /app "$IMAGE" \
        python bench/ablation.py --seeds 10 --seed 0
    elif [ "$1" = "burst" ]; then
      docker run --rm -e PYTHONHASHSEED=0 \
        -v "$REPO_ROOT":/app -w /app "$IMAGE" \
        python bench/burst.py --n "${2:-100000}" --workers "${3:-4}"
    else
      echo "usage: ./dev.sh bench {ablation|burst [N] [WORKERS]}" >&2
      exit 1
    fi
    ;;

  tier-ablation)
    "$0" build
    shift || true
    docker run --rm -e PYTHONHASHSEED=0 \
      -v "$REPO_ROOT":/app -w /app sentinel:dev \
      python -m bench.tier_ablation "$@"
    ;;

  calibrate)
    "$0" build
    shift || true
    docker run --rm -e PYTHONHASHSEED=0 \
      -v "$REPO_ROOT":/app -w /app sentinel:dev \
      python -m bench.calibrate_thresholds "$@"
    ;;

  clean)
    docker rmi -f "$IMAGE" 2>/dev/null || true
    find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
    ;;

  test)
    if [ -t 0 ]; then
      docker run --rm -t -e PYTHONHASHSEED=0 "$IMAGE" pytest -q --color=yes
    else
      docker run --rm -e PYTHONHASHSEED=0 "$IMAGE" pytest -q --color=yes
    fi
    ;;

  test-cold)
    # Verify the baked model loads without network access.
    # Requires the 5.5c Dockerfile bake. Fails if HF_HUB_OFFLINE is not set
    # or the cache is missing — which is the point.
    "$0" build
    docker run --rm --network none "$IMAGE" python -c "
from fastembed import TextEmbedding
m = TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/fastembed')
vec = next(m.embed(['offline load test']))
print('offline model load: OK, dim=384' if len(vec) == 384 else f'unexpected dim: {len(vec)}')
"
    ;;

  *)
    docker run --rm -v "$REPO_ROOT":/app -w /app "$IMAGE" "$@"
    ;;
esac
