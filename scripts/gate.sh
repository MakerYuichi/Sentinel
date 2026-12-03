#!/usr/bin/env bash
set -euo pipefail

echo "== lockfile hashes =="
grep -c -- '--hash=sha256:' requirements.lock

echo "== docker build =="
docker build -t sentinel:phase0 .

echo "== pytest inside image =="
docker run --rm sentinel:phase0 pytest -q

echo "== gate OK =="
