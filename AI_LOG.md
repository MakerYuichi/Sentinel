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


---

## Entry 003 — 2026-12-03 — `git add scripts/gate.sh` failed (file never created)

**What the AI did:** In the Phase 0 commit plan, the "build: Makefile and gate
script" commit ran `git add Makefile scripts/gate.sh`, but `scripts/gate.sh`
had never been created in any earlier step. Git rejected the pathspec, and the
Makefile sat untracked through the next three commits.

**Why it's wrong:** A commit cannot reference a file that does not exist. The
Makefile's `gate:` target points at `scripts/gate.sh` — so committing the
Makefile without the script would ship a broken `make gate`. The plan also
buried the script in a *commit* block rather than a *create-file* block, which
is exactly how it got missed.

**Diagnosis:** Plan ordering error. The plan listed the script inside the
`git add` line instead of as a `mkdir + write + chmod` step before the
commit. The failure was visible (`fatal: pathspec 'scripts/gate.sh' did not
match any files`) and `git status` showed `Makefile` untracked — that's the
signal that should have been caught before the next commit.

**Fix:** Created `scripts/gate.sh` (mkdir + write + chmod), verified
`make gate` passes (3 passed inside the image), then committed Makefile +
script together. AI_LOG entry 003 added in this same commit.

**Prevention:** Makefile targets that invoke a path (`./scripts/gate.sh`) now
have that path created *before* the commit that references it. Added a check:
`test -x scripts/gate.sh` before committing the Makefile.

---

## Entry 005 — 2026-12-03 — schema tests failed with ModuleNotFoundError: sentinel

**What the AI did:** Added `src/sentinel/schema.py` and `tests/unit/test_schema.py`
in Phase 1, but no `pyproject.toml` or `pythonpath` config. Running `make gate`
produced:
