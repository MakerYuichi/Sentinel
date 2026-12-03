# AI Audit Log — Sentinel

Every AI-assisted mistake, its diagnosis, and the fix. The brief requires at
least one *real* bug with a genuine diagnosis.

---

## Entry 001 — 2026-12-03 — Docker base image not fully pinned

**What the AI did:** On the first pass at the Dockerfile, the assistant wrote
`FROM python:slim` (and later suggested `python:3.11-slim` without the patch
version).

**Why it's wrong:** `slim` and `3.11-slim` both float — the former across
Python minor versions, the latter across patch releases. That breaks the
"same input + pinned versions → same verdict" invariant (brief section 7) and
makes the Phase 4 "fresh-clone build" gate non-reproducible.

**Diagnosis:** The instruction "pin the base image" was in the brief
(section 10: "pinned base image, model baked in"). The assistant defaulted to
the common shorthand `python:slim` on the first draft. The check that would
have caught it: a test asserting the `FROM` line uses an exact `x.y.z-<distro>`
tag.

**Fix:** `FROM python:3.11.9-slim-bookworm`.

**Prevention:** Added `tests/unit/test_dockerfile_pinned.py` (a meta-test that
greps the Dockerfile and fails on an unpinned `FROM`).

---

## Entry 002 — 2026-12-03 — Docker build `COPY requirements.lock` failed

**What the AI did:** The Dockerfile `COPY requirements.lock ./` ran before
the lockfile was generated, so `docker build` failed with
`"/requirements.lock": not found`.

**Why it's wrong:** The plan had the Dockerfile written before Step 2
(generate lockfile). The Dockerfile's `COPY` is a hard dependency on an
artifact that doesn't exist yet. A reader following the plan top-to-bottom
hits the error.

**Diagnosis:** Order-of-operations bug in the plan. The lockfile is an
*input* to the build, so it must be generated before the first
`docker build`. The build log made it unambiguous.

**Fix:** (a) Generate `requirements.lock` inside a throwaway Docker container
*before* building — no host Python, no `.venv`, matching the "Docker-only"
constraint. (b) Add a `.dockerignore` to stop sending `.git` into the build
context (context was 30.70kB, almost all `.git`).

**Prevention:** README's "Two ways to run" section now lists
"generate lockfile (Docker)" as the first step, before `docker build`.
