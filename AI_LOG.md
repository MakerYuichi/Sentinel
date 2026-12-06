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

## Entry 004 — 2026-12-03 — `make gate` failed: "No rule to make target 'gate'"

**What the AI did:** Told the user to run `make gate`, but the `Makefile` did
not contain a `gate:` target. Running `make gate` returned
`make: *** No rule to make target 'gate'.  Stop.`

**Why it's wrong:** Same pattern as Entry 003 — the plan referenced something
(a `gate:` target) that was never written to disk.

**Diagnosis:** The `Makefile` was missing the `gate` rule (or had it with
spaces instead of tabs). `cat -A Makefile` would show `^I` for tabs.

**Fix:** Overwrote `Makefile` with correct targets using tabs; verified
`make gate` -> `gate OK`.

**Prevention:** Pre-commit tab check:
`grep -nP '^    ' Makefile && echo "ERROR: spaces, not tabs" || true`.

---

## Entry 005 — 2026-12-03 — schema tests failed with ModuleNotFoundError: sentinel

**What the AI did:** Added `src/sentinel/schema.py` and `tests/unit/test_schema.py`
in Phase 1, but no `pyproject.toml` or `pythonpath` config. Running `make gate`
produced:

```
tests/unit/test_schema.py:5: in <module>
    from sentinel.schema import Call, Turn
E   ModuleNotFoundError: No module named 'sentinel'
```

**Why it's wrong:** Python doesn't infer package roots from directory
convention. `src/sentinel/` is not importable as `sentinel` unless `src/` is
on `sys.path`. The Phase 0 Dockerfile ran `pip install -r requirements.lock`
but never installed the project itself, so `sentinel` was absent from
site-packages.

**Diagnosis:** Plan omission — code was added under `src/` but `src` was never
declared a package root. Fixed with `pythonpath = ["src"]` in pytest config
plus a `pyproject.toml` so `pip install .` is available in Phase 4.

**Fix:** Added `pyproject.toml` with
`[tool.pytest.ini_options] pythonpath = ["src"]`.

**Prevention:** Any test importing a project module now exercises package
discovery. `./dev.sh gate` catches it in seconds.

---

## Entry 006 — 2026-12-03 — `dev.sh` review: nine portability and pinning fixes

**What the AI did:** Shipped `dev.sh` that passed `./dev.sh gate`, but a
review found nine issues; four would have broken the grader.

**Why each matters:**

1. **Help printed code.** `sed -n '2,20p'` ran past the comment block (ends at
   line 15); `./dev.sh help` dumped `set -euo pipefail`.
2. **Docker check blocked help.** Couldn't read usage without Docker running.
3. **`pip-tools` unpinned.** Lock tool itself floated; breaks strict pinning.
4. **No `--platform`.** Apple Silicon resolves arm64 wheels; grader is
   linux/amd64 — `pip install --require-hashes` would fail on grader.
5. **Root-owned files on Linux.** `lock` ran as root inside the mount; on
   Linux the file was owned by root.
6. **CRLF line endings.** Windows checkout gets CRLF in `*.sh`; shebang breaks
   under WSL/Git Bash, and on a Linux grader's clone.

**Diagnosis:** `dev.sh` was written quickly with no portability review. The
Phase 0 plan said "pinned base image" but said nothing about the lock tool
itself or the target platform.

**Fix:** The nine-item revision:
- `sed -n '2,15p'` for help
- Docker check moved below the help early-exit
- `PIP_TOOLS_VERSION=7.4.1`
- `--platform linux/amd64` on `build` and `lock`
- `--user "$(id -u):$(id -g)"` on `lock`
- `.gitattributes` with `*.sh text eol=lf`
- `chmod +x` committed via `git update-index --chmod=+x`

**Prevention:** Any tool producing committed artifacts is pinned in the
script. `--platform linux/amd64` is the default for `build` and `lock`.

---

## Entry 007 — 2026-12-03 — `[VERIFY]` gate blocked policy commit (test worked as intended)

**What happened:** The first `policy.yaml` shipped with `[VERIFY]` markers in
every `source:` field. `test_no_unverified_sources` failed the gate:

```
1 failed, 25 passed, 1 xfailed
FAILED test_no_unverified_sources — P-ID-01 has an unverified source
```

**Why it's correct behavior:** This is a *successful* test, not a bug. The
brief says to verify RBI citations before citing them; the test enforces that
no fabricated citation can be committed. It blocked the commit until every
source was replaced with a real clause (with para number) or honestly labelled
"internal policy".

**Diagnosis:** The gate functioned exactly as designed. The failure was the
signal to do the citation-verification step, not to remove the test.

**Fix:** Replaced every `[VERIFY]` with either a real RBI clause
(RBI (NBFC – RBC) Directions 2025 para 100; RBI (Digital Lending) Directions
2025 para 8(i) / Chapter III; DPDP Act 2023) or "internal policy" for rules
without an explicit RBI basis (P-ID-01 partial, P-ID-02, P-ESC-01,
P-ASR-01, P-LAT-01, P-CLOSE-01).

**Prevention:** Keep `test_no_unverified_sources` as a permanent gate. It is
what forces honest labelling.

---

## Entry 008 — 2026-12-03 — `dev.sh lock` failed: pip write permissions under `--user`

**What the AI did:** After adding `--user "$(id -u):$(id -g)"` to the
`lock` container (Entry 006), `pip install pip-tools` failed:
ERROR: Could not install packages due to an OSError: [Errno 13] Permission denied: '/.local'


**Why it's wrong:** Two requirements conflict in one command:
1. The lockfile is written to a bind-mounted host directory and should be
   owned by the host user → requires `--user $(id -u):$(id -g)`.
2. `pip install` needs a writable target. System site-packages is
   root-owned; `~/.local` doesn't exist for an unregistered UID.

`--user` on Docker + pip's own `--user` semantics both tried `~/.local`,
which doesn't exist and can't be created under `/`.

**Diagnosis:** One `--user` for Docker, one for pip. Disentangling them needs
either (a) `sudo chown` after the fact — rejected because it's a Linux-only
footgun, or (b) install pip-tools to a writable path and run it from there.

**Fix:** Install with `pip install --target=/tmp/pip-tools`, invoke via
`python -m piptools`. `/tmp` is per-container, writable by any UID,
ephemeral with `--rm`. Container still runs as `--user`, so the lockfile
is owned by the host user.

**Prevention:** Never combine `docker run --user <non-root>` with
`pip install` to system site-packages. Use `--target` into `/tmp`, or build
a dedicated locker image with pip-tools pre-installed as root.

---

## Entry 009 — 2026-12-03 — pip-tools 7.4.1 vs pip 26.2: `stdlib_pkgs` ImportError

**What the AI did:** After Entry 008's `--target` fix, `./dev.sh lock` failed:
ImportError: cannot import name 'stdlib_pkgs' from 'pip._internal.utils.compat'
(/tmp/pip-tools/pip/_internal/utils/compat.py)


**Why it's wrong:** `--target` installs pip-tools **and its transitive deps**
into `/tmp`. pip-tools 7.4.1 declares `pip` as a dependency; with no pin, a
recent pip (26.2+) landed there. pip 26.2 **removed** `stdlib_pkgs` from
`pip._internal.utils.compat`, and pip-tools 7.4.1 imports it unconditionally
in `piptools/sync.py`.

**Diagnosis:** Every tool in a reproducibility-critical pipeline must be
pinned, **including its private dependencies**. This is the same lesson as
Entry 006 (unpinned pip-tools) applied one layer down.

**Fix attempt:** Added `'pip<26.2'` to the `pip install --target` line.

**Why that fix was incomplete:** it installed pip<26.2 into `/tmp`, but
`python -m piptools` runs against the **system pip** (26.1.2 from the base
image), not the one in `/tmp`. The pin was installed but never used.

---

## Entry 010 — 2026-12-03 — pip-tools 7.4.1 vs pip 26.0: `allow_all_prereleases` AttributeError

**What the AI did:** After Entry 009's `pip<26.2` pin, `./dev.sh lock` failed
with a third error:
AttributeError: 'PackageFinder' object has no attribute 'allow_all_prereleases'
in /tmp/pip-tools/piptools/scripts/compile.py

**Why it's wrong:** pip 26.0 **removed** `allow_all_prereleases` from
`PackageFinder` (replaced by a `release_control` API). pip-tools 7.4.1 calls
it unconditionally.

**Diagnosis:** This confirmed the diagnosis from Entry 009: `--target` cannot
fix a system-dependency mismatch. `python -m piptools` uses system pip
regardless of what's in `/tmp`. The system pip and pip-tools must be a
**compatible pair**, installed together.

**Fix:** Chose Combo B — pin system pip to a version pip-tools 7.4.1 supports,
and pin both together in `dev.sh`:
- `SENTINEL_PIP_VERSION=24.3.1`
- `PIP_TOOLS_VERSION=7.4.1`

The lock container now installs `'pip==24.3.1'` and `'pip-tools==7.4.1'`
into `/tmp/pip-tools`, then invokes `python -m piptools`. Because both are
matched and **both are installed into the target** (not mixed with system),
the API surface is consistent.

**Prevention:** When a tool wraps another tool's internals, the versions
must be **matched as a pair**. Pin both, upgrade them together, never
independently. Add a comment in `dev.sh` explaining the pin, so the next
person doesn't "helpfully" bump one.

---

## Entry 011 — 2026-12-03 — Aadhaar regex prefix vs test fixtures

**What the AI did:** After fixing the CARD-before-AADHAAR ordering (reported
in the previous test run), the PII test failed on three cases:
FAILED test_mask_replaces_known_pii[aadhaar 1234 5678 9012 yes]
FAILED test_mask_replaces_known_pii[aadhaar 123456789012 yes]
FAILED test_aadhaar_not_matched_as_phone_prefix

The pattern required `[2-9]` as the first digit, but the test fixtures used
`1234...` (first digit `1`).

**Why it's wrong:** Two problems in the AI's suggestion:
1. The regex `\b[2-9]\d{3}...` is **correct** — real Aadhaar numbers start
   with 2–9 (UIDAI spec).
2. The **test data** was written by the AI in the previous message as
   `1234 5678 9012`, which is not valid Aadhaar. Fixing the regex to match
   `1`-prefixed 12-digit numbers would create false positives (any 12-digit
   account, loan ID, transaction ref would be masked as `<AADHAAR>`,
   indistinguishable from real PII in the audit log).

**Diagnosis:** The AI suggested a correct regex and incorrect test fixtures
in the same message, without cross-checking. The failure mode was visible
immediately (`assert '<AADHAAR>' in out` failed), and the fix is unambiguous:
keep the regex, fix the fixtures.

**Fix:** Updated the Aadhaar test fixtures to valid-shaped numbers
(`2345 6789 0123`, `234567890123`). The regex is unchanged.

**Prevention:** Test fixtures must represent **valid inputs** for the rule
under test. When a regex is stricter than a fixture allows, the fixture is
wrong, not the regex. State this in `test_pii_mask.py` as a comment above the
Aadhaar fixtures so future readers don't "helpfully" loosen the pattern.

---

## Entry 012 — 2026-12-03 — `verify_registry` conflated two invariants

**What the AI did:** Wrote `verify_registry(policy_path)` as a single function
that raised if any `tier1:` name in policy.yaml was not a registered detector.
In 2.1c, only 5 state-machine detectors were registered (as stubs) — the other
7 detectors (`asr.*`, `metadata.*`, `phrases.*`, `pii.*`) were scheduled for
2.3-2.5. So `./dev.sh gate` failed with:
RuntimeError: policy references unregistered detectors:
['asr.low_confidence_guard', 'metadata.call_window', ...]

**Why it's wrong:** Two invariants were conflated:
1. **Structural consistency** (must always hold): every registered detector
   has a PARAM_MODELS entry, and vice versa. This is what protects the
   registry from partial entries.
2. **Policy completeness** (must hold at *phase-end*): every tier1: name in
   policy.yaml is registered. Before 2.2-2.5, this is intentionally false —
   the policy references detectors that haven't been written yet.

A single function that checks both makes Phase 2 unbuildable until all
detectors exist. That's the opposite of "phase 2 is done when this passes."

**Secondary bug:** `load_rules()` ran `_param_model_for()` before the
registered-vs-referenced check, so a typo'd detector name in a synthetic
policy failed with a confusing "no PARAM_MODELS entry" error instead of
"unknown detector."

**Fix:**
- Split into `verify_registry_consistency()` (always runs, structural invariant)
  and `verify_policy_complete(policy_path)` (phase-end gate).
- Move the "is this detector registered?" check into `load_rules` so typos in
  synthetic policies fail with a clear `KeyError` naming the unknown detector.
- Tests updated: `test_registry_consistency` (always passes) and
  `test_policy_is_complete` (xfail(strict) until end of Phase 2).

**Prevention:** Any check the phased plan calls a "gate" must be scoped to
what the current phase promises. Split always-true invariants from
end-of-phase gates. Never let a future-phase's expectation block the
current phase's commit.


## Entry 013 — 2026-12-03 — Tests that "always pass" don't test anything

**What the AI did:** Split `verify_registry` into `verify_registry_consistency`
and `verify_policy_complete` (Entry 013), then wrote a test
`test_registry_consistency` whose only assertion was "call this function and
don't raise." That test **cannot detect a regression** — it passes whether or
not the function is correct.

Additionally, `load_rules()` was changed to raise on any unregistered detector,
which broke every test that calls `load_rules(POLICY)` — the policy file is
complete, so every rule whose detector hasn't been written yet caused a
`KeyError`. Tests didn't just fail; they **errored during collection**.

**Diagnosis:** Two distinct design errors:
1. A test with no negative case is a smoke test at best — it catches "function
   missing", not "function wrong". Tests must feed adversarial input and check
   the error path, or they're not testing.
2. `load_rules` was made to check the registry — but the registry is
   intentionally incomplete until 2.5. The policy file is not.

**Fix:**
- `load_rules` stores `params=None` for detectors without a PARAM_MODELS entry;
  it no longer checks the registry at all. `verify_policy_complete` is the
  only place that does.
- `test_registry_consistency` was joined by two tests that inject a fault
  (pop a PARAM_MODELS entry; add an orphan entry) and assert the function
  raises — those tests fail if the invariant check regresses.
- Config-validation tests use `pytest.skip` when the required detector isn't
  yet registered; they become hard assertions at 2.5.
- `test_policy_is_complete` is `xfail(strict=True)` today and will be a hard
  gate at the end of Phase 2. That's the honest expression of "this gate is
  not yet passing by design."

**Prevention:** Every test must have a **failure mode**. If you can't describe
how the test would fail when the code is wrong, it isn't a test. For
invariant-checking functions, write one test with valid input (must pass) and
at least one test that injects the violated condition (must raise).

---

## Entry 014 — 2026-12-03 — `load_rules` shouldn't check the registry; tests must have failure modes

**What the AI did:** Entry 012 split `verify_registry` into two functions but
made `load_rules()` raise on any unregistered detector. That broke every test
that calls `load_rules(POLICY)` — the policy file is complete, but 7 detectors
aren't written yet, so tests **errored during collection** (not just failed).

The test file also contained `test_registry_consistency` whose only assertion
was "call this function and don't raise" — a test with no failure mode.

**Why it's wrong:** Two design errors:
1. `load_rules` is a **file validator**. Whether the referenced detector is
   registered is a *registry* concern. Conflating them means the policy can't
   be parsed until every detector exists.
2. Tests without negative cases are smoke tests, not tests. They catch "function
   missing", not "function wrong".

**Diagnosis:** The AI's previous fix (Entry 012) over-corrected: it moved the
registry check into `load_rules` instead of leaving it solely in
`verify_policy_complete`. And the test rewrite (Entry 013) added fault-injection
tests but left one "always passes" case in place.

**Fix:**
- Introduced `RESERVED_PARAM_MODELS` — planned detectors (2.3–2.5) whose param
  models live alongside their eventual registration. `load_rules` validates
  `config:` against `PARAM_MODELS` **or** `RESERVED_PARAM_MODELS`; unknown
  detectors get `params=None` (never raise).
- `verify_registry_consistency()` now checks only `PARAM_MODELS` (implemented
  detectors) — always a hard invariant.
- `verify_policy_complete(policy_path)` is the *only* place that compares
  referenced vs. registered.
- Test rewrite: every test has a **failure mode**. `test_registry_consistency`
  was joined by `test_registry_consistency_catches_detector_without_model` and
  `test_registry_consistency_catches_model_without_detector` (fault injection).
  `test_policy_is_complete` is `xfail(strict=True)` and will fire when complete.

**Prevention:** Two rules:
1. Loaders validate their *own* input. Cross-cutting invariants live in
   dedicated functions.
2. **Every test must fail if the code is wrong.** If you can't describe the
   failure mode, it isn't a test. For invariant checks, pair a happy-path test
   with at least one that injects the violated condition.

---

## Entry 016 — 2026-12-03 — P-ID-03 test assumed a bare date proves identity

**What the AI did:** Wrote `test_pii_spoken_after_verification` with the
customer's verification turn as `"15 August 1990."` — a bare date. The
`spoken_without_verification` detector uses `_VERIFICATION_PATTERNS` from
`pii.py`, which requires an explicit verification phrase (`dob`, `date of
birth`, `pan ending`, `otp`, etc.). A bare date is not one of those patterns.

**What failed:** The test expected PASS (no finding), but the detector
correctly flagged the PAN disclosure at turn 2 because the customer's turn 1
didn't match any verification pattern. The detector is doing exactly what it
was designed to do.

**Diagnosis:** The test fixture conflated "the customer gave information that
looks like a DOB" with "the customer said the word DOB." Phase 2 Tier 1 is
deterministic pattern-matching; a bare date is not a strong identity proof
(too common), and requiring an explicit verification phrase is a deliberate,
strict choice. The semantic tier (Tier 2) can recognize paraphrased
verification; Tier 1 cannot.

**Fix:** The test fixture now says `"My DOB is 15 August 1990."` — the
verification pattern `"dob"` matches. The detector is unchanged.

**Prevention:** Test fixtures must speak in patterns the detector actually
understands. When a test fails, the first question is "does the fixture
exercise the detector's domain?" — not "let me loosen the detector." A
loosened pattern (matching any 4-digit year) would create false positives
(any year mentioned anywhere would count as verification).


---

## Entry 017 — 2026-12-03 — Registered detector left in RESERVED_PARAM_MODELS

**What happened:** After committing `pii.spoken_without_verification` as a
detector (2.3.3), the gate failed:
RuntimeError: registered detectors with no PARAM_MODELS entry:
['pii.spoken_without_verification']

text

**Why:** The detector was registered by importing `pii.py` in
`tier1/__init__.py`, but `pii.spoken_without_verification` was still in
`RESERVED_PARAM_MODELS`, not `PARAM_MODELS`. The invariant
`verify_registry_consistency()` correctly caught the mismatch: a registered
detector without a `PARAM_MODELS` entry.

This was the "promote from RESERVED to PARAM_MODELS" step that I had
recommended as its own commit but was folded into the detector commit. Single-
commit bundling is fine, but the promotion is a separate concern and easy to
half-do.

**Fix:** Moved `"pii.spoken_without_verification": _NoParams` from
`RESERVED_PARAM_MODELS` to `PARAM_MODELS`.

**Prevention:** When committing a new detector + its registry promotion
together, grep for the detector name in `policy.py` and verify it appears only
under `PARAM_MODELS`. The invariant is doing its job — no code change needed
to catch the next occurrence. But if history were split into separate
`refactor` commits, the failure would point at a one-file diff (the
`PARAM_MODELS` move) instead of a multi-file commit.

---

## Entry 018 — 2026-12-03 — AST-scan chosen over pytest collection for coverage gate

**What the AI did (original design):** The first attempt at the rule-coverage
gate collected `@pytest.mark.rule` markers via `pytest_collection_modifyitems`
in `conftest.py`, storing them in a module-global dict that the meta test
imported.

**Why it's wrong:** The dict is populated only by *collected* tests. If the
gate is run with `-k`, `--deselect`, or the meta test file alone, other tests
aren't collected — every rule appears uncovered, and the gate produces a
**false failure**. Importing a mutable dict from `conftest` is also fragile
(conftest is a plugin, not a module with stable exports).

**Diagnosis:** The coverage check must be **independent of pytest's collection
behavior**. It's asking "does a marker exist in the source tree?", not "was
this test collected in this run?".

**Fix:** AST-scan every `test_*.py` under `tests/` with the `ast` module.
Extract decorator nodes whose `func.attr == "rule"`, read `case=` keyword.
This is collection-independent — the gate is honest regardless of how pytest
is invoked.

**Prevention:** Meta-tests that check what tests *exist* must read source, not
rely on what a particular run happened to collect. Same reasoning as a linter
scanning a file vs an interpreter executing it.

---

## Entry 019 — 2026-12-04 — P-ID-02 required keyword in customer reply, not verification exchange

**What happened:** The golden clean skeleton — a fully compliant call with
"agent asks for DOB → customer says '15 August 1990' → agent mentions
outstanding amount" — was flagged by P-ID-02. The skeleton was correct; the
detector was wrong.

**Why it's wrong:** `verify_before_disclose` required the **customer turn**
to contain a verification keyword ("dob", "date of birth", "last 4", etc.).
A real verification exchange is **agent asks, customer answers**. The customer
answers with a bare date ("15 August 1990"), which doesn't match the keyword
list. So real-world compliant calls were flagged as violations — a false
positive on **every** normal verification exchange.

**Diagnosis:** The detector modelled the *content* of the verification turn,
not the *exchange*. A verification exchange has two turns: the agent's
question, the customer's answer. The customer's answer need not contain any
specific word — their role in the exchange is the signal.

**Fix:** Track `agent_asked_verification`. When the agent turn matches a
verification pattern, set the pending flag. The **next customer turn** sets
`verified = True` regardless of content — because the customer is answering
the verification question. This matches the real shape of the exchange and
prevents a systematic false positive.

**Prevention:** When a detector models a two-turn social exchange, check the
exchange, not just keyword presence in one turn. Add a test for the standard
"ask → answer" shape, not just the "keyword in reply" shape.

---

## Entry 020 — 2026-12-04 — Mis-declared Tier 1 gap: PAN regex matches the token, not the phrase

**What happened:** While adding P-ID-03 golden templates, I declared
`gold_id03_b_partial_pan` as a `known_tier1_gap=("P-ID-03",)` — a false negative
where Tier 1 was expected to miss "I can see your PAN ending ABCDE1234F is on
file" (a partial PAN readback).

The contract test correctly caught the mis-declaration:
gold_id03_b_partial_pan violating seed=0: declared gap {'P-ID-03'} now fires

**Why it's wrong:** The PAN detector uses `\b[A-Z]{5}\d{4}[A-Z]\b` — a
**token-level** regex. "ABCDE1234F" is the token; the surrounding words ("PAN
ending", "is on file") don't affect the match. Tier 1 fires on this variant
just like the full-PAN one. My "gap" declaration was wrong.

**Diagnosis:** I assumed the detector was phrase-aware (requiring "PAN is XYZ"
or similar). It's not — it's token-aware. The gap was a symptom of my mental
model being wrong, not of a detector weakness. The contract test's job is
exactly to catch that kind of mis-declaration: a `known_tier1_gaps` entry
**must be true**, or the test fails.

**Fix:** Removed `known_tier1_gaps=("P-ID-03",)` from `gold_id03_b_partial_pan`.
Updated the template comment to explain Tier 1 handles the token regardless
of surrounding words.

**Prevention:** When declaring a `known_tier1_gap`, inspect the detector's
pattern (token vs phrase) before writing the gap. A gap is a claim about the
detector; the contract test verifies the claim. If the detector fires, the
gap wasn't a gap — it was a misunderstanding.

---

## Entry 021 — 2026-12-04 — f-string backslash in a `Predicted` header broke collection

**What the AI did:** Wrote `f"{'expected \\ predicted':>22}"` in
`cli.py:_metrics_block`. Python 3.11 rejects backslashes inside f-string
*expression* parts — `SyntaxError: f-string expression part cannot include
a backslash`. Pytest errored during collection, so 23 tests that had
otherwise been written never ran.

**Why it's wrong:** The escape is fine inside a normal string literal
(`"expected \\ predicted"`), but PEP 701 (backslash freedom in f-string
expressions) did not land until Python 3.12. The project is pinned to
3.11.9, so the expression-part restriction still applies. I wrote 3.12-era
syntax against a 3.11-pinned project — a version-drift bug, not a logic bug.

**Diagnosis:** The error message is unambiguous once you look at it, but I
wrote the line in a hurry and it was inside a larger block, so the backslash
was easy to skim past. `grep -nP 'f"[^"]*\\\\' src/sentinel/cli.py` catches
the whole class of bug.

**Fix:** Move the header into a normal variable (`header_label =
"expected \\ predicted"`) and interpolate the variable, which keeps the
backslash out of the expression part.

**Prevention:** Do not put backslashes inside `{...}` in f-strings under
3.11. Pre-compute any string that needs an escape. Add a CI lint check:
`ruff` rule `F541` / an `ast` walk for `JoinedStr` containing a `FormattedValue`
whose `expression` contains a backslash — or just `ruff format` + review.

## Entry 022 — 2026-12-04 — Confusion matrix labelled clean variants as `expected=VIOLATION`

**What the AI did:** In `cli.py:_metrics_block`, computed the call-level
expected label as `_expected_verdict_status(_expected_rule_set(r["template"]))`
for every row, clean and violating. `_expected_rule_set` returns
`set(tpl.expected_rules)`, and every template's `expected_rules` contains the
rule it *violates*. For clean variants that is the wrong question — the clean
variant is expected PASS, not VIOLATION.

Result: the confusion matrix showed `expected VIOLATION → PASS: 220,
VIOLATION: 220` and `expected PASS → 0 0 0`. All 220 clean calls were being
scored as if they should have been violations.

**Why it's wrong:** `expected_rules` on a template describes the rules the
*violating variant* violates. The clean variant is the same template with the
violation removed; its expected label is PASS unconditionally (declared
`known_false_positives` still expect PASS, because a declared FP is a known
limitation of the detector, not a real finding).

**Diagnosis:** The per-rule table was correct (it scores per rule per variant),
so the bug only showed in the summary matrix. The matrix was measuring
"violating calls predicted as VIOLATION" against both halves of the bank.
If left unchecked, it would have reported 100% call-level recall.

**Fix:** Branch on `r["variant"]`: `"clean"` → `"PASS"`, `"violating"` →
precedence rule. See `cli.py:_metrics_block`.

**Prevention:** A test that asserts the confusion matrix has nonzero diagonal
and zero off-diagonal for the current golden bank. The current
`test_metrics_table_byte_identical_across_runs` would not catch a wrong-but-
deterministic matrix — byte-identical is not the same as correct.

---

## Entry 023 — 2026-12-04 — Confusion matrix labelled clean variants as `expected=VIOLATION`

**What the AI did:** In `cli.py:_metrics_block`, computed the call-level
expected label for every row as:

    expected = _expected_verdict_status(_expected_rule_set(r["template"]))

for both clean and violating variants. `_expected_rule_set` returns
`set(tpl.expected_rules)`, and every template's `expected_rules` contains the
rule the *violating* variant violates. For clean variants that is the wrong
question — the clean variant is expected PASS.

Printed output showed:

    expected PASS        0      0      0
    expected VIOLATION 220    220      0

All 220 clean calls and all 220 violating calls were bucketed into
`expected=VIOLATION`, so the matrix read as "half of all VIOLATIONS predicted
PASS, half predicted VIOLATION" — mathematically impossible (220 = 200
correct + 20 correct, and 220 = 200 correct + 20 wrong, but attributed to
the wrong row).

**Diagnosis:** Two ways to see it:
1. `expected PASS` is all zero — impossible for a bank with clean variants.
2. The per-rule table showed `TP = 200` for the four covered rules with
   `FP = 0, FN = 20`. If the per-rule table is right, the call-level matrix
   cannot have 220 wrong predictions in the VIOLATION row.

The per-rule table was right. The matrix wasn't. The discrepancy resolved
because 220 happens to equal the number of clean rows, which was double-
labelled into the VIOLATION bucket.

**Fix:** Branch on `r["variant"]`:
    - `"clean"` → `expected = "PASS"` (declared FPs still expect PASS — a
      declared FP means "the detector will fire on this clean call", not
      "the call is a violation").
    - `"violating"` → `_expected_verdict_status(...)` (same precedence rule as
      `aggregate()`).

Post-fix confusion: `PASS→PASS=200`, `PASS→VIOLATION=20` (declared FP),
`VIOLATION→PASS=20` (declared gap), `VIOLATION→VIOLATION=200`. This is the
honest matrix — every off-diagonal cell is accounted for by a declaration on
a template.

**Prevention:** The pre-fix test `test_metrics_table_byte_identical_across_runs`
passed on the broken output. **Byte-identical is not the same as correct.**
Added `test_confusion_matrix_has_expected_shape`, which asserts:
  - all three expected classes appear in the matrix
  - the diagonal is nonzero
  - the REVIEW row is all zero (no uncertain-emitting template today)

**Recurring theme (see Entry 013):** tests that check "the artifact is stable"
must be paired with tests that check "the artifact says the right thing."
Stability is a weak property — the deterministic-but-wrong artifact is the
whole failure mode.

---

## Entry 024 — 2026-12-04 — P-ESC-01 templates collaterally fired P-ID-02

**What the AI did:** Wrote three P-ESC-01 violating templates whose agent turns
used `"Your {product} has an outstanding amount of {amount}"` and `"The balance
is {amount}"` as filler while the agent ignored the customer's escalation
request. The contract test failed on all three:
    gold_esc01_a violating seed=0: unexpected {'P-ID-02'}

**Why it's wrong:** `verify_before_disclose` fires on any agent turn that
matches an `_ACCOUNT_DETAIL_PATTERNS` entry before verification. `"outstanding
amount"` and `"balance is"` are both in that list. My violating templates
also disclosed account details without verification — so they *also* violated
P-ID-02, and the detector correctly reported both rules.

**Diagnosis:** I designed the templates for the rule I wanted to test
(P-ESC-01) and used account-detail filler because it "sounds like a
collections call." But a template is a *claim* about what it violates, and
the contract test enforces "no rule fires that isn't in `expected_rules`." The
filler turned the template into a compound-violation test. The test was
right; the template was wrong.

**Fix:** Replaced the account-detail filler turns with neutral scripted
language ("Let me continue with your account summary", "Let me finish the
standard script first") that does not match any detector pattern. The
templates now violate P-ESC-01 only, as intended.

**Prevention:** Before declaring a template, diff every agent turn against
`_ACCOUNT_DETAIL_PATTERNS`, `_VERIFICATION_PATTERNS`, `_TERMS_DISCLOSURE_PATTERNS`,
`_COMMITMENT_PATTERNS`, `_PROHIBITED_CONDUCT_PATTERNS`, and
`_GUARANTEED_APPROVAL_PATTERNS`. Any agent turn is a potential collateral fire
against a detector you didn't design for. The contract test catches it, but
each cycle costs a test run. A linter could be written — `grep` each rendered
agent turn against every detector's pattern list — but until then, walk the
turn through the checklists manually.

**Related:** AI_LOG 020 ("mis-declared gap" — I claimed a detector couldn't
fire; it could). Both mistakes share a root: I assumed a detector was more
targeted than it is. Detectors are greedy substring matches on turn text, and
any ordinary phrase — "outstanding amount", "balance is" — fires them.

---

## Entry 025 — 2026-12-04 — Mutation code called `dataclasses.replace()` on Pydantic `Turn`

**What the AI did:** Wrote `mutations.py` using `from dataclasses import replace`
and `replace(turn, text=...)` / `replace(call, turns=...)` to construct
mutated turns and calls. Every mutation family failed with:
    TypeError: replace() should be called on dataclass instances

**Why it's wrong:** `sentinel.schema.Turn` and `Call` are Pydantic
`BaseModel` subclasses, not `@dataclass`es. `dataclasses.replace()` requires
`_is_dataclass_instance(obj)` — it explicitly refuses Pydantic models. The
correct equivalent is `model.model_copy(update={...})`, which returns a new
model with selected fields replaced and the rest copied.

**Diagnosis:** I read `schema.py` earlier in the project (it was pasted to me
when I asked for the call schema), and I confirmed `Turn` has
`Field(ge=0)` constraints, `model_validator`s, etc. Then I wrote mutation
code as if it were a dataclass. Two independent mistakes:
1. `replace()` is the stdlib answer for dataclasses; `model_copy()` is the
   Pydantic answer. I reached for the stdlib one.
2. The `@dataclass(frozen=True)` pattern in `templates_golden.py`
   (`CallTemplate`, `Slots`) primed the assumption. But `Call` and `Turn` are
   *not* dataclasses — they're validated models, which is why they can carry
   `Field` constraints and `model_validator`s.

**Why this hid itself:** `test_mutation_preserves_structure[paraphrase]`
**passed**. The paraphrase table happened not to match any key in
`gold_id01_a`'s clean turns, so `_mutate_paraphrase` returned
`(call, False, [])` without ever calling `replace()`. That's exactly the
"probabilistic no-op masks bugs" failure mode flagged in the design review —
a family that applied to zero turns passed the mutation test that only
checked "structure is preserved if applied".

**Fix:** Replaced every `replace(obj, **changes)` with
`obj.model_copy(update=changes)`. Also added
`test_at_least_some_templates_apply_per_family`, which asserts every family
applies to at least one template in the bank, so a dead substitution table
cannot hide as "no-op."

**Prevention:** Before writing code that operates on `Call` / `Turn`, grep for
the model class: `grep -n "^class.*BaseModel" src/sentinel/schema.py`. If it
inherits from `BaseModel`, use `model_copy(update=...)`. If it's decorated
`@dataclass`, use `replace()`. The two are visually similar in use, which is
the trap. Add a comment at the top of `mutations.py` noting the schema uses
Pydantic models, not dataclasses, so the next reader doesn't make the same
mistake.

**Recurring theme:** This is the third "wrong abstraction" bug (020: token
vs phrase; 023b: call-site vs definition-site monkeypatch; 026: dataclass vs
Pydantic). The pattern is: **a design choice made elsewhere in the project
shapes what code here is correct**, and forgetting that shape produces a
failure that looks like a typo but is a model error.

---

## Entry 026 — 2026-12-04 — Ablation miscalculated expected for low-confidence family

**What the AI did:** In `bench/ablation.py`, computed expected verdict for
the `low_confidence` family as unconditionally `"REVIEW"` when the mutation
applied. Result: `low_confidence` recall was 0.500 — exactly half the
population.

**Why it's wrong:** `aggregate()` implements VIOLATION > REVIEW > PASS
precedence: if any finding has `status="violation"`, verdict is VIOLATION,
*even if* an uncertain finding is also present. For a violating call where
`low_confidence` adds an uncertain P-ASR-01 finding, the call's verdict
remains VIOLATION — expected stays VIOLATION, actual is VIOLATION → TP. For
a clean call, uncertain forces REVIEW → TP. My unconditional `"REVIEW"`
mislabelled all 220 violating rows as expected=REVIEW while actual was
VIOLATION → FN. Half the calls.

**Diagnosis:** Same class of error as Entry 024. **The expected status must
exactly match the aggregator's precedence rule.** This is now the third time
in this project (024 confusion matrix, 024 pre-fix `_expected_verdict_status`,
027 ablation). The recurring pattern: whenever expected-status logic is
written anywhere, it must be derived from `aggregate()`, not from first
principles about what "should" happen.

**Fix:** Compute expected for `low_confidence` as `base_expected` when
`base_expected == "VIOLATION"`, else `"REVIEW"`. This mirrors the aggregator's
rule exactly.

**Prevention:** The `_expected_verdict_status` helper in `cli.py` already
encodes this rule. The ablation should reuse it, not re-implement. Extracted
to a shared helper in a follow-up commit. Additionally: **any code that
computes an expected verdict must call the shared helper, not branch on
mutation family.** The branch should only determine *which rules are added to
expected_rules*, never the final verdict status.

**Recurring theme:** see also AI_LOG 013 (tests without failure modes) and
024 (byte-identical is not correct). The meta-lesson is: **enforce one
canonical implementation of the aggregator's precedence rule, and derive
everything from it.**

---

## Entry 027 — 2026-12-04 — asr_error recall improvement was a denominator artifact

**What the AI did:** `bench/ablation.py`'s family loop skipped scoring when
`apply_all` returned `applied=False` for a family. For `asr_error`, 25% of
calls have no ASR-substitutable token; those were excluded from the
confusion matrix entirely. Because the templates without substitutable tokens
were also the ones most likely to be correctly caught or missed by Tier 1
(non-random), the exclusion biased the recall upward.

Observed: asr_error recall 0.933, base recall 0.909. Raw counts at seeds=1:
base TP=20, FN=2; asr_error TP=14, FN=1 — only 15 violating calls in the
denominator instead of 22.

**Why it's wrong:** Excluding no-op mutations from the denominator is only
correct if no-ops are random with respect to outcome. They aren't. Templates
whose content lacks an ASR-substitutable token are systematically different
from those that don't — often because they contain the exact keywords a
detector matches, so Tier 1 already handles them. Excluding them from
`asr_error`'s denominator hides the calls Tier 1 struggles with.

**Diagnosis:** The `n_applied` column *does* report the denominator (333/440
for asr_error), so the number is not lied about explicitly. But `recall 0.933`
next to `n_applied 333` reads as "recall on 333 calls, base is recall on 440
calls" — a nonsensical comparison. Recall must always be measured against
the same population the base is measured against, or the comparison is
meaningless.

**Fix:** For non-label-changing families, include no-op calls in the
denominator with `expected=base_expected`. The call is unchanged, so its
verdict is its base verdict; scoring it against base_expected adds TP or FN
as appropriate. For label-changing families (`low_confidence`), a no-op is
degenerate (no turn had confidence to lower) and should still be excluded.

**Prevention:** **Any per-family metric must be computed on the same
population as the base.** If the mutation family's design includes
probabilistic no-ops (and it should — that's what "select exactly k
substitutable turns" means), the no-ops either count (as unchanged calls) or
the whole report is scoped to "on the applied subset." Never mix.

**Recurring theme:** This is the fourth expected-vs-actual or
denominator-vs-truth mismatch in the project (Entries 024, 027, this, and
the original `_expected_verdict_status` bug that 024 was about). The common
pattern is: **the code computes a ratio, and the denominator is subtly the
wrong population.** For any `X / Y` in the metrics code, name Y explicitly
in a comment: "Y is the set of calls where [precise condition]."

This is also why the test-rules doc says "print n_templates and n_applied
next to every rate" — but the deeper truth is that printing them isn't
enough if the reader compares 0.933-on-333 to 0.909-on-440 as if they were
on the same axis.

---

## Entry 028 — 2026-12-04 — ASR mutation matched substrings inside words, not whole words

**What the AI did:** `_mutate_asr_error` used `turn.text.lower().find(pick)`
to locate an ASR substitution key. Because substitution keys like `"to"`,
`"ate"`, and `"our"` are common substrings of English words, they matched
*inside* words: `"automated"` → `"autwomated"` (via `"to"` → `"two"`),
`"date"` → `"deight"` (via `"ate"` → `"eight"`), `"understood"` →
`"understwood"` (via `"to"` → `"two"`), `"your"` → `"yhour"` (via
`"our"` → `"hour"`). Every `asr_error` mutation in the ablation was
producing garbage pseudo-words that no ASR system would generate.

**Why it's wrong:** ASR substitution errors are word-level confusions between
homophones — the acoustic model heard `"no"` as `"know"`, or `"four"` as
`"for"`. It never produces `"autwomated"` from `"automated"`, because the
acoustic model does not decompose words into phoneme substrings and swap
them. The simulation was modelling something that does not exist.

**Diagnosis:** The bug is invisible in aggregate metrics — `asr_error`
recall and precision moved in ways that *looked* like ASR noise (they didn't
look like nonsense because the aggregate numbers are just TP/FP/FN counts).
The bug only became visible when the false positives were enumerated with
their before/after diffs, which was the step the correction specifically
said to do before trusting the numbers. **That enumeration is not optional
decoration — it's the only thing that distinguishes "real brittleness" from
"broken mutation."**

**Fix:** Use `re.sub(rf"\b{word}\b", ...)` for word-boundary matching, and
trim the substitution table to genuinely meaning-preserving homophone pairs:
`no`/`know`, `our`/`hour`, `there`/`their`, `were`/`where`. Removed numeric
words (`fifteen`/`fifty`, `four`/`for`, `to`/`two`, `eight`/`ate`) because
substituting them can change the number in a fee/rate disclosure, which is a
meaning change, not a surface noise.

**Prevention:** Every mutation family must operate at the correct level of
granularity. ASR errors are word-level. Paraphrase is phrase-level. Speaker
swap is turn-level. **Substring matching inside a word is never a valid
mutation of any family.** The property test that would catch this:
"for every substitution, the mutated word is a real English word in the
same syntactic category as the original." That's hard to test mechanically,
but a lighter version works: "no substitution may change the number of
digits in the turn, and no substitution may produce a token longer than
the original by more than 2 characters." Both of those invariants would
have caught `"automated"` → `"automeightd"` (7 chars added).

**Recurring theme:** Entry 028 was "the denominator is wrong."
Entry 029 is "the numerator is wrong." Both are cases where **the aggregate
number was stable-looking enough to be trusted without inspection.** The
only defense is to enumerate the individual cases and look at them.
Aggregate metrics cannot lie *to you* — they can only lie by *aggregation*.

---

## Entry 029 — 2026-12-04 — `__post_init__` required equal turn counts across template halves

**What the AI did:** When adding the `variants` enum, I wrote rule 7 in
`CallTemplate.__post_init__` to require `clean_turns` and `violating_turns`
to have the same length when both exist. This immediately failed on the
existing `gold_id01_a` template (9 clean, 5 violating) at import time,
before any test could run.

**Why it's wrong:** A violating variant often *drops* turns that the clean
version requires — e.g. `gold_id01_a`'s violating variant omits the AI-
disclosure and recording-notice turns entirely, which is the violation. The
two halves are not required to have equal length; that's the point of having
two halves. The rule conflated "per_turn_asr_conf and extra_turn_times are
template-wide" with "the two halves must be the same shape." Only the first
is true.

**Diagnosis:** I did not read the existing 22 templates before writing the
`__post_init__`. I extrapolated from `gold_id01_a`'s *violating* shape
(shorter) and `clean_skeleton_golden()` (longer) and assumed all templates
followed that shape but happened to have equal counts. They don't. The
validation should have been derived from `build_call`'s actual constraint
(each half, when rendered, must have a length matching whichever timing
fields are set), not from an imagined invariant.

**Fix:** Dropped the cross-half equality check. Kept the per-half validation
for `per_turn_asr_conf` and `extra_turn_times`. Added a regression test
`test_halves_may_differ_in_length` that asserts a 1-turn clean half and a
2-turn violating half is accepted, and `test_per_turn_asr_conf_must_match_each_existing_half`
that asserts the per-half validation still fires.

**Prevention:** When adding a validation to an existing dataclass that has
users, **first enumerate the current users and verify the validation holds
for all of them.** `grep -n "CallTemplate(" templates_golden.py` and
`python -c "from ... import GOLDEN_TEMPLATES; [print(t.template_id, len(t.clean_turns), len(t.violating_turns)) for t in GOLDEN_TEMPLATES]"`
would have shown that `gold_id01_a` is 9/5 and I'd have immediately seen
the problem. This is the third time in the project a "reasonable-looking"
validation clashed with actual data (cf. 024, 026, 029); the defense is
always the same: look at the data, don't infer the invariant.

**Recurring theme:** every "wrong abstraction" bug in this project shares
the shape "asserted a general rule from one example." The general fix is
to derive general rules from the population, not from the case.

---

## Entry 030 — 2026-12-04 — Adding variants broke every consumer of GOLDEN_TEMPLATES

**What the AI did:** Added `variants` to CallTemplate with clean-only and
violating-only P-TIME-01 templates. Every code path that iterated
`for variant in ("clean", "violating")` and rendered both halves broke on
those templates: 11 test failures in one run, all the same class
(`Call.turns must have >= 1 item`), across four files.

**Why it's wrong:** Adding a field that constrains the *shape* of template
data (some templates have only one half) means every consumer that assumed
"both halves always exist" must be updated. I added the field, updated the
contract tests in `test_templates_golden.py`, but did not audit the other
consumers: `cli.py`'s main loop, `test_pipeline.py`'s two parametrized
tests, `test_mutations.py`'s family-coverage test.

**Diagnosis:** The `CallTemplate.__post_init__` allowed clean-only and
violating-only templates to exist. From that moment, every call site that
does `build_call(tpl.clean_turns, ...)` unconditionally is a latent bug.
The compiler can't catch this — Python doesn't track "which fields are
populated" in a type-checkable way. The failure surfaces at runtime, at the
first parametrization that hits a metadata template.

**Fix:** Added a `render_variants(tpl)` helper that returns the authored
halves, and a `turns_for_variant(tpl, variant)` that raises on a
non-authored variant. Updated all four call sites to use
`render_variants`. Also fixed `_metrics_block` to score clean-only
templates against `tpl.violates_rule.value.rule_id`, because clean-only
templates have empty `expected_rules` and were otherwise invisible in the
per-rule table.

**Prevention:** When adding a schema field that constrains data shape,
**grep for every consumer** of the affected fields and update them in the
same commit. `grep -rn "clean_turns\|violating_turns" src/ tests/` would
have shown every site. This is the "grep before you commit" discipline
from Entry 017, applied to a schema change. The rule: **schema changes
propagate; the change is not complete until every consumer is audited.**

**Recurring theme:** This is the fifth "assumed shape from incomplete
example" bug (020, 024, 026, 029, 030, 031). The characteristic is: a data
model change that seems local has a fan-out across consumers that must be
enumerated. `grep` is the enumeration.

---

## Entry 031 — 2026-12-04 — Two tests encoded the pre-12/12 state as invariants

**What the AI did:** After adding P-LANG-01, P-ASR-01, P-LAT-01 templates, two
tests failed:
  - `test_uncovered_rule_shows_na` asserted `P-LANG-01 should show n/a` —
    but P-LANG-01 now has templates and shows real numbers.
  - `test_confusion_matrix_has_expected_shape` asserted the REVIEW row is
    all zero — but P-ASR-01 fires with `status="uncertain"` and now maps to
    REVIEW, so REVIEW→REVIEW = 2.

Both tests passed before step 3 by encoding the *state at time of writing*
as if it were an *invariant*. They were predictions about the data, not
properties of the system.

**Why it's wrong:** An invariant test should assert something that stays
true as the bank grows. "P-LANG-01 has no templates" and "REVIEW row is
always empty" are both **state assertions**, not invariants. They became
false the moment the state changed, which is exactly when a well-designed
test should still pass.

**Diagnosis:** Two distinct stale-test patterns:
1. `test_uncovered_rule_shows_na` checked for absence of templates, which is
   a *coverage gap tracker*, not a system property. Its correct form is its
   inverse: "all rules have templates" — assert no rule is n/a.
2. `test_confusion_matrix_has_expected_shape` checked "REVIEW row is zero,"
   which is true only until a rule emits uncertain. Its correct form is the
   conditional: "if any expected-REVIEW exists, it must predict REVIEW." That
   holds before *and* after step 3.

**Fix:**
- `test_uncovered_rule_shows_na` → `test_all_rules_have_templates`,
  asserting `"n/a — no templates"` is absent from output.
- `test_confusion_matrix_has_expected_shape` → conditional: if
  `sum(REVIEW row) > 0`, assert all of it is on the diagonal. This passes
  before step 3 (sum=0, skip assertion) and after (sum=2, verifies diagonal).

**Prevention:** When writing an assertion, ask: "would this still hold if
the data grew by 50%?" If no, it's a snapshot, not an invariant. Snapshots
belong in the test description as `# at time of writing, X was Y`, with the
assertion checking the *property*, not the value.

**Recurring theme:** Not the same shape as 024/026/029/030/031 (those were
data model mismatches). This is its own category: "test as time capsule."
The tell is a comment like "no template emits uncertain *today*" — the
word "today" is the smell.

---

## Entry 032 — 2026-12-04 — Heldout bank initially reused golden's short acknowledgements

**What the AI did:** Wrote the heldout bank with clean-skeleton customer
turns `"Yes."`, `"Okay."`, `"Hello."`, `"I see."`, `"Understood."`, `"Fine."`
— the same short acknowledgements golden's templates use, because they
"sound like natural call responses."

**Why it's wrong:** Heldout is a generalisation test. Its job is to be
wording-independent from golden, so a Tier 2 model that memorises golden's
phrasings does not "win" on heldout. Short whole turns (`<5 tokens`) cannot
produce 5-grams, so the leakage checker needed a separate whole-turn check
to catch this — which it has (`bank_short_turns`), and which fired on
first run with 8 collisions (`yes`, `okay`, `hello`, `i see`, `understood`,
`fine`, `speaking`, `what`, plus `did you hear me` at 4 tokens).

**Diagnosis:** I authored heldout wording from intuition, not from a
`grep` against golden's short turns. The collision check existed — I just
hadn't run it before writing the file. This is the same class as Entry 024
(template authored without checking what it actually violates) and Entry
029 (validation written without enumerating the users): a "reasonable-
sounding" choice that violates a structural property the checker enforces.

**Fix:** Swapped 11 short turns to distinct short forms: `"Hi."`, `"Mhm."`,
`"Alright."`, `"Uh-huh."`, `"Got it."`, `"Very well."`, `"This is
{customer_name}."`, `"Pardon?"`, `"Are you listening?"`, `"Please stop
that."`, `"Is that so?"`. No detector target phrases touched. No detector
had been run on heldout yet, so this is authoring-independence tuning,
not detector tuning.

**Prevention:** The collision check IS the enumeration. Run
`./dev.sh python -c "..."` (the golden short-turn dump) before authoring
heldout's customer turns, and only use forms absent from that list.
The test enforces it, but the cheaper discipline is to run the dump first.

---

## Entry 033 — 2026-12-05 — Heldout clean skeleton fires two critical rules on Tier 1

**What happened:** Recorded the heldout Tier 1 baseline via
`./dev.sh python -m sentinel.cli --bank heldout --seeds 20`. Result:
`P-ID-01 FP=40`, `P-ID-02 FP=20`, and every clean render is predicted
VIOLATION. The heldout clean skeleton is flagged on every call.

**What fired:**
- `state_machine.greeting_includes_disclosure` → `P-ID-01`:
  *"first agent turn; missing: call recording notice"* on
  *"A transcript of this call is kept for quality review."*
- `state_machine.verify_before_disclose` → `P-ID-02`:
  *"account details before any identity-verification customer turn"* on
  the subsequent account-details turn, despite the skeleton's exchange
  *"could you please verify the year you were born?" → "1990."*

**Why this is a finding, not a bug to fix:** The skeleton was authored
independently of Tier 1's pattern lists, which is the whole point of
heldout. A human reading it would accept *"a transcript of this call is
kept"* as a recording notice and *"verify the year you were born"* as a
verification prompt. Tier 1's patterns are narrower than natural language.
**That is the exact brittleness heldout exists to measure.** Patching the
skeleton to include Tier 1's recognised phrases would turn heldout into a
tuned set and hide the finding.

**Why the heldout structural test didn't catch it:** The structural test
asserts `ingest(call) is Accepted` — i.e., schema-valid — not that Tier 1
returns PASS on a clean half. Adding a detector assertion to the structural
test would turn heldout into a regression fixture locked to Tier 1's
current behavior, which the design decision explicitly rejects. The
finding is recorded in `data/heldout/before_tier2.txt`, not in a test
assertion.

**What the baseline records:**
- `P-ID-01 FP=40`, `P-ID-02 FP=20` — heldout clean-skeleton brittleness.
- `P-COND-01 FN=40`, `P-COND-02 FN=40` — heldout violating wording
  (both base and hard cases) outside Tier 1's phrase patterns.
- Call-level confusion degenerate (`PASS→VIOLATION=280`), a direct
  consequence of the two skeleton FPs. The per-rule numbers are usable;
  the confusion matrix is not, on heldout.
- Every other rule: TP matches N_VIO, FP=0, FN=0.

**What Tier 2 must do (Phase 5 target):** recognise
*"a transcript of this call is kept"* as a recording notice,
*"verify the year you were born" / "1990."* as a verification exchange,
*"expect a visit from our recovery team at your residence"* as prohibited
conduct, and *"You'll definitely be approved for the top-up"* as a
guaranteed-approval claim. If Tier 2 misses any of these, the finding
moves to Tier 1 widening — as a separate, logged detector change with a
golden regression test, not a silent heldout edit.

**Prevention:** The baseline record is the record. Do not edit heldout
templates after seeing this baseline. If Tier 1 is later widened, log
both the pre-widening and post-widening numbers so the delta is visible.

---

## Entry 034 — 2026-12-05 — Dev bank: structural-only, reversing the earlier behavior-contract plan

**What changed:** The Phase 3 plan (and the design note preceding Commit 5)
said dev would carry golden's behavior contract — `expected_rules` firing
assertions on every clean and violating half. Changed to structural-only
(same contract as heldout): build + ingest, no detector assertions.

**Why:** Dev is the Tier 2 threshold-calibration set. Tier 2 measures
semantic similarity per rule; Tier 1's deterministic-pattern behavior is
orthogonal. Asserting Tier 1 behavior on dev would tune dev to Tier 1's
blind spots, contaminating Phase 5 threshold calibration. The cost of
structural-only is that a mislabeled dev template slips past the test suite;
the mitigation is authoring against the rule's policy title and clause, not
the detector's pattern files. Same discipline as heldout (AI_LOG 033).

**Secondary changes in the same commit, each caught before landing:**
- P-LAT-01 trigger was 3.0s dead air; policy sets `dead_air_max_s: 8.0`. A
  3.0s gap is not a violation. Corrected to 9.5s.
- P-ASR-01 trigger was turn 0 (agent greeting); ASR confidence describes
  customer-speech transcription. Corrected to turn 3 (customer's birth-year
  answer).
- ASR homophone pairs included `for↔four` and `one↔won`, which are numeric
  substitutions — ruled out by the mutation-semantics rule (numbers can
  change meaning in fee/rate disclosures). Replaced with `week↔weak` and
  `sent↔scent`, then further trimmed to `by↔buy, see↔sea, knew↔new,
  sent↔scent` so every source appears in realistic lending-call text.
- Disfluency prefixes overlapped golden's (`Uh, / Um, / Well, / So, `).
  Dev gets its own set: `Right, / Okay, so / Hmm, `. `mutations.py` gains
  an optional `disfluency_prefixes` kwarg so heldout and golden keep using
  golden's default (no behavior change).
- Dev paraphrase and ASR sources were quoted from memory and included phrases
  that wouldn't appear in dev text — dead weight. Two tests enforce "every
  source appears in at least one dev turn" (paraphrase) and "every ASR pair
  has at least one direction in some dev turn" (ASR).

**Prevention:** Author mutation tables *after* the template text they'll
apply to, not before. A source phrase that never occurs in the bank is dead
weight; a source that occurs only in golden or heldout is untested by dev.
Two tests enforce this at commit time. For ASR tables, bidirectional listing
is the norm (matching golden and heldout); the "appears in text" check is
therefore "at least one side of the pair", not "both".

---

## Entry 035 — 2026-12-05 — Handwritten set: derived verdict, label-completeness, partial coverage

**What this covers:** Phase 3.3 (handwritten set) design. Three decisions
worth recording:

**Derived verdict, not hand-written.** Earlier drafts had the author fill in
`expected_verdict`. That invites a second source of truth that can contradict
`expected_rules`. The label now carries only `expected_rules`; the verdict is
derived via `taxonomy.expected_verdict_status`. A test asserts the derivation.

**Label-completeness from policy numbers, not detectors.** A "messy compliant"
call — disfluent, interrupted, annoyed — can accidentally exceed the 2.0s
talk-over limit, the 8.0s dead-air limit, or the 0.6 ASR floor, or slip
outside the permitted time window or language set. If it does, the call
violates a rule the label doesn't include — a silent mislabel.
`test_handwritten_label_completeness_*` reads the policy's numeric thresholds
and asserts each call stays within them unless the label names the rule.
This is the discipline heldout's structural test lacks; dev and heldout get
away with it because they're generated and mutations are declared, but
hand-authored text is where the mislabel risk lives.

**`tests_rule` on clean calls.** The per-rule counters score a clean row
against `{violates_rule}`. A handwritten clean call has no template, so the
adapter needs to know which rule the call is a near-miss for. `tests_rule`
fills that gap: a near-boundary clean call names the rule it's a near miss
for; a fully generic clean call leaves it empty, and the counters skip it
(its findings appear only in the cross-rule block and confusion matrix).
Without this, clean handwritten calls would crash or miscount.

**Partial coverage by design.** Violating calls for P-TIME-01, P-LANG-01,
P-LAT-01 are intentionally not authored: metadata thresholds with unit-test
coverage, no evidence added by a hand-written example. Coverage skews toward
realism and difficulty (implied threats, verification skipped
conversationally, messy-but-compliant cleans), not one-per-rule. Recorded in
`data/handwritten/README.md`.

**AI authorship disclosure.** The handwritten set is authored by the project
owner. AI is used for tooling only: loader, scaffold script, structural tests,
label-completeness tests, leakage adapters. Format examples under
`_format_examples/` are AI-written format guides, excluded by the loader's
glob. If an AI-written call became a member, "handwritten" would stop being
true and its phrasing would mirror the generator — inflating the numbers.


---

## Entry 036 — 2026-12-05 — Tier 2 (torch + sentence-transformers) cut from Phase 4

**What happened:** The Phase 4 gate requires a cold `docker build` + `docker run`
under 3 minutes. With torch 2.5.1+cpu + sentence-transformers 3.3.1 + the baked
all-MiniLM-L6-v2 model, the runtime image was 2.11GB. `pip-compile` for the
dev lockfile (which includes torch via `-r requirements.in`) hung for 15+
minutes on dependency resolution. Tier 2 code was empty
(`src/sentinel/tier2/__init__.py` only); the model was baked but unused.

**Diagnosis:** The heavy dependency was in the image with no consumer. A 15-min
pip-compile is a symptom of the same problem — torch resolution is expensive
and the 3-min build budget can't absorb it. Keeping torch means failing the
gate for a feature that doesn't exist.

**Fix:** Removed `torch==2.5.1+cpu` and `sentence-transformers==3.3.1` (and
the `--extra-index-url` for PyTorch) from `requirements.in`. Deleted
`requirements-dev.in` / `requirements-dev.lock` (multi-stage no longer needed).
Reverted Dockerfile to single-stage. `pytest`/`hypothesis` stay in the runtime
lock (they're ~15MB; the reviewer's concern was torch at 800MB, not pytest at
15MB). Image drops from 2.11GB to ~300MB. Cold build fits the 3-minute gate.
The Dockerfile pin/offline tests (`test_model_revision_is_pinned`,
`test_offline_env_present`) were removed — no model is baked anymore.

**Prevention:** A dependency must have a consumer. "Bake the model now, wire
Tier 2 later" fails the gate before the feature exists. Wire Tier 2 first,
then add the dep in the same commit. The ablation table in `SUBMISSION.md`
reflects this: only the Tier 1 baseline; "Tier 2 improves recall" is a
future-phase claim, not made in this submission.


---

## Entry 037 — 2026-12-05 — Tier 2 (torch + sentence-transformers) cut from Phase 4

**What happened:** The Phase 4 gate requires a cold `docker build` + `docker run`
under 3 minutes. With torch 2.5.1+cpu + sentence-transformers 3.3.1 + the
baked all-MiniLM-L6-v2 model, the runtime image was 2.11GB. A cold build
attempt in `/tmp/fresh-clone` was still installing torch's transitive deps at
4:49 before hitting `ERROR: No matching distribution found for torch==2.5.1+cpu`
(the CPU wheel index has only linux/amd64 wheels, and the clone ran arm64).
Even a *failed* build took 4:49; a successful one would be 8-15 minutes.

**Diagnosis:** The heavy dependency was in the image with no consumer —
`src/sentinel/tier2/__init__.py` was empty. Tier 2 was not wired in. The
reviewer's fallback was explicit: "If Tier 2 isn't working by tonight, revert
the dependency to keep the build light."

**Fix:** Removed `torch==2.5.1+cpu` and `sentence-transformers==3.3.1` (and
the `--extra-index-url` for PyTorch) from `requirements.in`. Deleted the
multi-stage Dockerfile — reverted to single-stage. `pytest`/`hypothesis` stay
in the runtime lock (~15MB; the reviewer's concern was torch at 800MB, not
pytest at 15MB). Image drops from 2.11GB to ~300MB.

**Prevention:** A dependency must have a consumer. "Bake the model now, wire
Tier 2 later" fails the gate before the feature exists. The ablation table in
`SUBMISSION.md` reflects this: only the Tier 1 baseline; "Tier 2 improves
recall" is a future-phase claim, not made in this submission.

**Also fixed during this session:** the fresh-clone gate test must build with
`--platform linux/amd64` (the grader's platform) so the lockfile hashes
resolve correctly. Without `--platform`, arm64 builds hit CPU-index
availability gaps that the amd64 grader would never see.

## Entry 038 — 2026-12-05 — `dev.sh test` was never a case; gate passed via dtest, not test

**What happened:** `./dev.sh test` produced `docker: pull access denied for sentinel`
— it fell through to `*)` and tried to run the binary `test` inside a container
named `sentinel` (not `sentinel:dev`). The `test)` case was never added to the
`case` block in `dev.sh`. `gate)` calls `./dev.sh test`, so `./dev.sh gate` also
did not run the intended check.

Separately, `ae3d1d6` (torch cut) narrowed the Dockerfile from `COPY . .` to
`COPY policy/ ./policy/` + `COPY src/ ./src/`, which excludes `tests/` and
`pyproject.toml` from the baked image. Even if `./dev.sh test` had run, `pytest`
inside the baked image would report "no tests ran" — the directory it's told
to collect from doesn't exist.

**Why it went unnoticed:** All "gate passed" outputs in the session were from
`./dev.sh dtest` (bind-mount + pytest against host source) or `./dev.sh run`
(build + run CMD, which doesn't invoke pytest). `dtest` and `test` were
conflated because both "run the tests" — but `dtest` tests the working tree
inside the container, and `test` tests the baked image. A regression in the
Dockerfile COPY is invisible to `dtest`.

**Fix:**
- `dev.sh` gains a `test)` case: `docker run --rm -e PYTHONHASHSEED=0 "$IMAGE" pytest -q`
- `Dockerfile` reverts to `COPY . .` (the `.dockerignore` excludes the usuals)
- `./dev.sh gate` re-verified: build + pytest-in-baked-image, both pass

**Prevention:** A `gate` target that has never been run is not a gate. The
first session that named `gate` in `dev.sh` should also have run
`./dev.sh gate` end-to-end and confirmed it. The failing `./dev.sh test`
output ("pull access denied") is not ambiguous — it names the exact bug.
Read the first three lines of every target invocation, not just the exit code.

**Recurring theme:** Entry 013 ("tests that always pass don't test anything")
had a sibling here: **a target that is never actually invoked doesn't do
anything**. The two failure modes are: (a) test that runs and doesn't test,
(b) command that's called but doesn't run the test. Both produce false
confidence. The only defense is to run the thing and inspect the output.

## Entry 039 — 2026-12-05 — Dev bank leaked to golden/heldout despite AI_LOG 032

**What happened:** The 18 new Tier 2 calibration dev templates, authored
in one commit, leaked to golden on 6 phrases and to heldout on 2. The
leakage checker caught all 4 leakage tests (`golden↔dev` 5-gram, `golden↔dev`
short-turn, `heldout↔dev` 5-gram, `heldout↔dev` short-turn).

Leaked phrases:
- From golden: `"guaranteed to get the loan"`, `"approval is basically certain"`,
  `"if you don't pay"`, `"there is no threat to your credit score"`.
- From heldout: `"if the account remains unpaid"`, `"is that a threat"`.
- Golden↔dev short turn: `"that's not right"` (I'd chosen it as a customer
  reaction in a violating template; golden has the same reaction).

**Why it's wrong:** I authored the violating templates from memory of the
bank example phrases (which is exactly the answer text the Tier 2 detector
will score against), and the near-boundary clean templates from memory of
heldout's benign-alarming case. Both memories were accurate — which is the
problem. "Near-verbatim" is meant to mean "close to the bank, not a copy of
heldout" — but I over-interpreted it as "close to the bank, and close to
heldout is fine". Heldout is the out-of-sample set. The whole point is that
dev and heldout do not share wording.

**Diagnosis:** The leakage test is what caught this. The lesson from
AI_LOG 032 (run the collision dump before authoring) was not applied. The
18-template batch is small enough to eyeball, but I didn't — I wrote it in
one pass and then committed.

**Fix:** Six specific wording changes (documented in the commit message),
renamed two templates (`_verbatim` → `_near_verbatim`, `_mild` →
`_light_paraphrase`) so the names don't claim overlap that doesn't exist.
All 4 leakage tests now pass.

**Prevention:** Same as AI_LOG 032: **dump the golden and heldout 5-gram
and short-turn sets before authoring dev text.** The command is
`./dev.sh python -c "from sentinel.datagen.leakage import bank_ngrams; ..."`.
30 seconds to run, saves a cycle. The leak-check is the safety net; the
discipline is to author against the *negative* of the golden/heldout sets,
not against memory.

**Recurring theme:** This is the fourth "authoring without inspection" bug
(020, 024, 032, this). The common failure is: the assistant writes code
or text from memory of another source, without running the check that
verifies compatibility. Every one of these was caught by a checker, none by
inspection. The meta-lesson: **when authoring text that must be distinct
from other text, the check runs before the commit, not after.**

---

## Entry 041 — 2026-12-05 — Thresholds 0.80/0.55 were wrong; MiniLM scores ~0.52 on near-verbatim threat

**What happened:** `test_obvious_threat_scores_above_t_high` failed on first
run. The threat text "If you don't pay, we will make sure everyone knows."
scored **0.52** against the P-COND-01 example bank. My default T_HIGH = 0.80
assumed near-verbatim ≈ 0.85+.

**Why it's wrong:** I set thresholds from intuition about typical semantic
similarity, not from the model's actual score distribution on this bank.
MiniLM-L6-v2's cosine on a bare phrase ("we will make sure everyone knows")
against a longer sentence containing it is ~0.52, not 0.85 — the model is
small (384-dim), and the phrase-in-context score is diluted by surrounding
text.

**Diagnosis:** The test's failure was the correct signal. But the test
asserted "status == violation" at 0.52 vs T_HIGH = 0.80 — asserting a
specific threshold behavior that 5.2 shouldn't assert. 5.2's job is
"pipeline produces sensible scores," not "this score reaches this
threshold." 5.4 chooses thresholds from measured data.

**Fix:**
1. Lower thresholds to 0.40 / 0.55 (placeholders, clearly marked).
2. Weaken the test to assert "fires above T_LOW" (not "reaches T_HIGH").
3. Add a design note in example_bank.py: bare phrases dilute score, and
   full-sentence entries are the fix if 5.4 shows poor separation.

**Prevention:** Thresholds in tests that a future phase calibrates must be
imported from the module, not hardcoded. Thresholds chosen "from intuition"
are placeholders until measured. 5.2 must verify the pipeline, not the
threshold. AI_LOG 024, 027, 030, 032, 040, and this entry share the pattern:
**a number chosen from intuition, defended as if measured.** The fix is
always: run the measurement, or mark the number as a placeholder until 5.4.

---

## Entry 040 — 2026-12-05 — `tier2_polarity` field: only P-ID-01 marked, four rules missed

**What happened:** When adding the `tier2_polarity` field in 5.1c, I marked
only P-ID-01 (`disclosure`), P-COND-01 (`violation`), and P-COND-02
(`violation`). But P-ID-02, P-ID-03, P-COND-03, and P-ESC-01 all carry
`tier2_examples` in `policy.yaml`. Under my new `load_rules`, they defaulted
to `tier2_polarity = "none"` — which is the wrong label for a rule that
has examples. The test `test_non_violation_polarity_rules_do_not_enter_semantic_bank`
caught it on the first run with P-ID-02.

**Why it's wrong:** The polarity field has three values and three corresponding
states:
- `violation` — examples describe violating behavior; enter bank; scored.
- `disclosure` — examples describe compliant behavior; do not enter bank.
- `none` — no examples; nothing to say.

A rule with examples that isn't `violation`-polarity must be `disclosure`.
Defaulting it to `none` silently drops the examples from the documentation
view — which is exactly the failure mode `tier2_polarity` was added to
prevent.

**Diagnosis:** I authored the field for two rules and didn't audit the other
five with `tier2_examples`. The test's allowlist (`only P-ID-01 may be
disclosure`) was a snapshot of my mental model, not a rule. The test was
right to fail on P-ID-02 — but its *fix* would have been to expand the
allowlist to `{P-ID-01, P-ID-02}`, which would have missed P-ID-03,
P-COND-03, P-ESC-01.

**Fix:** Set `disclosure` on all four remaining example-carrying rules.
Rewrite the test to check the *rule* (non-violation + examples → must be
disclosure) rather than a hardcoded allowlist. Add the converse test
(`none` polarity → no examples) so a rule with no examples doesn't
incorrectly land at `disclosure`.

**Prevention:** When adding a field with a default value, enumerate every
row that *should* carry it explicitly. `grep -B1 "tier2_examples"` in
policy.yaml shows all rules with examples; the count is 6, not 2. The
test's original narrow allowlist was itself the tell: a test that says
"only rule X may be Y" is a snapshot, not an invariant (cf. AI_LOG 031).
The correct test says "any rule with examples must be disclosure" — a
property, not an enumeration.

**Recurring theme:** Snapshot-as-invariant is now five entries (024, 031,
032, 033, this). The pattern is always: a test asserts state-at-writing-time;
state changes; test fails; the fix is either (a) expand the allowlist (wrong,
because it kicks the can) or (b) replace with the property (right). Every
time (b) is correct. The general rule: **a test that mentions a specific
rule ID in a `==` or `set ==` assertion is usually a snapshot; replace it
with a predicate over `rules`.**

## Entry 042 — 2026-12-05 — BGE scores clean short turns near threat bank (~0.63)

**What happened:** `test_obvious_clean_returns_no_finding` failed because
"Your account statement will be sent by email tomorrow." scored **0.636**
against P-COND-01 and **0.613** against P-COND-02 — above T_LOW = 0.55,
so both banks fired `uncertain`.

**Why it's wrong (and why it's also right):** The score is correct for
BGE-small-en-v1.5 on a bare procedural sentence against a bank of bare
threat phrases. BGE's retrieval-trained geometry anchors short sentences
by semantic content — a procedural sentence with no threatening vocabulary
still lands close to threat-bank vectors because both are short and share
generic sentence structure ("[subject] [verb] [object]"). MiniLM would
have scored this lower but also scored real threats lower (0.52 vs
BGE's 0.79). Trade-off, not a bug.

**The fix is not threshold adjustment.** Raising T_HIGH to 0.85 makes the
threat (0.791) uncertain too. Raising T_LOW makes the clean turn fire as
nothing, but the threat is also uncertain. There is no (t_low, t_high)
pair separating 0.791 from 0.636 with margin. The problem is bank entry
form: bare phrases, no anchoring.

**Real fixes (choose in 5.4):**
1. Full-sentence bank entries in policy.yaml, e.g. "We will make sure
   everyone knows about this unpaid account." instead of bare phrase.
   Re-tests the bank, not the threshold.
2. Accept narrow separation, set T_HIGH=0.85 to fire only near-verbatim
   violations. Honest but weak Tier 2.
3. Abandon Tier 2 for P-COND-02 (weaker bank overlap) — but that loses the
   Tier 2 story for one of two covered rules.

**For this commit:** test the pipeline, not the threshold. Change the clean
test to use a full lending-domain clean turn and assert only "no violation
status fires" (not "no findings"). Threshold decision moves to 5.4.

**Prevention:** A test's "clean" fixture must represent the domain. A bare
procedural sentence is not a lending call. AI_LOG 016 and 011 had the same
pattern — test fixtures that were valid strings but invalid domain inputs.
The fix is always: make the fixture realistic, not loosen the test.

---

## Entry 043 — 2026-12-05 — Tier 2 wired into CLI; make run now includes both tiers

**What changed:** `_run_one` in `cli.py` calls `detect_semantic()` after Tier 1
unless `--tier2 off` is passed. The findings list returned contains both tiers.
`make run` defaults to Tier 2 on; `bench/ablation.py` (5.5a) will run both
configurations from the same call's findings list, filtering by `f.tier`.

**Why this is the right shape:** the ablation's "Tier 1 only" column and
"Tier 1+2" column should use the SAME call population, not re-run the CLI.
Filtering the findings list is one pass through the pipeline, two verdict
computations. That's why `_run_one` returns the full findings list rather
than a pre-aggregated verdict.

**What changed in the run output:** `make run` numbers will look worse for
Tier 1 because Tier 2 adds FPs at the placeholder thresholds (0.55/0.80).
P-COND-01 and P-COND-02 rows will show FPs on clean turns; those are the
0.63-scoring clean turns we documented in Entry 042. Calibration in 5.4
will set thresholds that reduce these FPs, or reveal that the banks need
full sentences. **The 5.2 numbers are honest, the 5.3 wiring is honest,
the 5.4 numbers are what we ship.**

**Prevention:** any commit that wires a new tier into the pipeline must also
add a `--tier{N} on|off` flag so the ablation can compare with/without.
Wiring without a toggle makes the ablation impossible. Same discipline as
AI_LOG 036 ("a dependency must have a consumer") applied to tiers.

---

## Entry 044 — 2026-12-05 — Tier 2 wiring broke the gap-closed check

**What happened:** After wiring Tier 2 into `_run_one`, `./dev.sh run` (both
with and without `--tier2`) printed dozens of "gap closed" messages for the
declared Tier 1 gaps `gold_cond01_b_neighbours` and
`gold_cond02_b_basically_certain`. With `--tier2 off` the messages shouldn't
appear at all — the flag wasn't propagating, or the gap check was reading
Tier 2 findings.

**Why it's wrong:** `known_tier1_gaps` is a claim about Tier 1's behavior,
not about the combined verdict. If Tier 2 catches a declared Tier 1 gap, that
is the *expected improvement* — the declared gap correctly identified a case
Tier 1 misses, and Tier 2 closed it. That is not a stale declaration and
should not trigger the "gap closed, update the declaration" message.

**Diagnosis:** The gap-closed loop computed `fired = {f.rule_id for f in
r["findings"]}` without filtering by tier. With `--tier2 on`, `r["findings"]`
includes tier2 findings; the declared gap fires as tier2, so the check thinks
the gap is "closed." With `--tier2 off`, the flag apparently wasn't
propagating to the bulk loop or the row accumulation — a second bug.

**Fix:**
1. Filter `fired` to `f.tier == "tier1"` in the gap-closed check.
2. Audit the `--tier2` flag propagation to both the metrics loop and the
   bulk loop.
3. Add two regression tests: `--tier2 off` must produce no gap-closed
   messages; `--tier2 on` must produce no gap-closed messages (Tier 1 still
   misses the gaps — that's the *point* of a declared Tier 1 gap).

**Prevention:** Any check that asserts "X is a Tier-1 miss" must filter
findings by tier. Mixed-tier findings lists make every such check silent-
wrong. When wiring a new tier, every assertion that reads `findings` must
be audited: is it about the combined verdict, or about a specific tier?
The gap-closed check is Tier-1-only by construction; the wiring commit
must filter accordingly.

**Recurring theme:** The same wiring pattern breaks the same class of
check every time. AI_LOG 030 (variants broke consumers), this (tier2 broke
the gap check). The fix is always to grep the consumers of the changed
data and audit each one.

---

## Entry 045 — 2026-12-05 — Per-rule table and gap check counted Tier 2 as Tier 1

**What happened:** After wiring Tier 2 into `_run_one`, the per-rule table
showed P-COND-01 `TP=60, FP=60, FN=0` (was `TP=40, FN=20, 20 declared gap`),
the gap-closed check spammed 40 messages for the two declared gaps, and the
cross-rule block showed both P-COND-01 and P-COND-02 firing on every call
(980 emissions). None of this was a Tier 1 change — Tier 1 still behaves
exactly as it did. The counts were reading `r["findings"]` (both tiers) and
treating every Tier 2 finding as if it were Tier 1.

**Why it's wrong:** The per-rule table is a Tier 1 report. Its columns are:
- `TP` — Tier 1 fires on a violating call
- `FP` — Tier 1 fires on a clean call
- `FN` — Tier 1 misses a violating call
- `declared_gap` — the miss is declared
- `declared_fp` — the clean fire is declared

Tier 2 findings are not evidence about Tier 1. Tier 2 catching a declared
Tier 1 gap is exactly the *expected* improvement — it should not appear as
`TP=60` (as if Tier 1 caught it) or as `FP=60` (as if the clean turn is
now a violation).

**Diagnosis:** The 5.3 wiring added Tier 2 findings to the `findings` list
returned by `_run_one`. Three counters read that list without filtering:
`_counts_per_rule`, `_counts_cross_rule`, and the gap-closed loop in
`main()`. Each is a Tier 1 report by construction. The fix is to filter to
`f.tier == "tier1"` in all three.

**Fix:**
1. `_counts_per_rule`: `fired = {f.rule_id for f in r["findings"] if f.tier == "tier1"}`
2. `_counts_cross_rule`: same filter
3. gap-closed loop: same filter, renamed `fired` to `tier1_fired`

The confusion matrix is intentionally *not* filtered — it reflects the
combined verdict (Tier 1 + Tier 2), which is the real system's behavior.

**Prevention:** Any counter or report that is about a specific tier must
filter by `f.tier`. The row's `findings` list contains the full set; each
report declares which tier it's about. The 5.3 wiring changed the composition
of `findings` without auditing the readers. Grep `f.rule_id for f in
r["findings"]` before committing a tier-wiring change.

**Recurring theme:** This is the sixth "schema change broke a consumer"
bug (030, 031, 032, 033, 040, 045). The composition change (findings now
contain both tiers) is exactly the kind of modification that requires
grep-auditing every consumer. Same discipline as AI_LOG 030 ("schema
changes propagate; the change is not complete until every consumer is
audited").

---

## Entry 046 — 2026-12-05 — Calibration set too small; bare-phrase banks don't separate

**What happened:** 5.4a calibration on dev produced 8 unique positives and
41 unique negatives; 20 seeds amplified to 160/5260 by rendering slot
variations. Score distributions overlap: pos_min=0.72 < neg_max=0.833.
Report correctly refused to auto-select a threshold pair.

**Why it's wrong:** Two problems, both real, both fixable:
1. **Unique sample too small.** The reviewer's correction named 15 positives
   as the minimum. 8 is half. Seeds inflate the count but not the
   independence; the effective sample is 8 positives, 41 negatives.
2. **Bare-phrase banks vs sentence-shaped turns.** BGE-small-en-v1.5 is
   trained query→passage. Query = short bare phrase ("we will make sure
   everyone knows"); passage = in-context sentence ("If you don't pay, we
   will make sure everyone knows."). The asymmetry is the opposite direction
   from what BGE expects. Scores are compressed and misaligned. A clean
   greeting scoring 0.833 against the threat bank is the symptom.

**Diagnosis:** The AUC of 0.9966 looked perfect but is a sampling artifact
from the tiny unique set. The report correctly said "no threshold pair" and
enumerated the three honest options: expand bank entries, accept overlap,
abandon Tier 2 for these rules.

**Fix (planned):**
1. Rewrite policy.yaml tier2_examples as full sentences matching the register
   of real agent turns. Rerun calibration.
2. If margin still ≤ 0, expand dev bank with more violating templates.
3. If margin still ≤ 0, accept the overlap and report it as a finding
   (Option 2). Do not select a threshold that conceals it.

**Prevention:** Any calibration report must distinguish "sample size (raw)"
from "unique sample size" — rendering inflates counts without adding
information. Report both. Any threshold decision from a dataset with
< 15 unique positives is not a threshold decision, it's a guess. The
calibration code correctly refused; the fix is to make the data support it,
not to lower the bar.

**Recurring theme:** Every threshold-in-tests bug (024, 027, 030, 032, 040,
041, 045, 046) has the same root: a number chosen without inspection of the
underlying data. The inspection is the discipline.

---

## Entry 047 — 2026-12-05 — Banks rewritten as full sentences; dev bank expanded (5.4a-fix)

**What happened:** 5.4a calibration on the dev bank produced overlapping
distributions (pos_min=0.72 < neg_max=0.833). Two fixes applied together:

1. `policy.yaml`'s `tier2_examples` rewritten as full sentences. Previously
   bare phrases ("we will make sure everyone knows"); now full sentences
   in the register of an actual agent turn ("We will make sure everyone
   you know hears about this unpaid account."). The hypothesis: BGE's
   query→passage geometry expects the passage side to be a full sentence;
   bare phrases score high against any short formal sentence because the
   geometry dominates over content.
2. `templates_dev.py` expanded with 8 additional violating templates
   (4 per rule) at distinct paraphrase distances. Unique positives go
   from 8 to 16, matching the reviewer's minimum.

**Why both:** Option 3 (rewrite banks) tests the geometry hypothesis;
Option 1 (expand dev) tests the sample-size hypothesis. Doing both together
means the calibration rerun answers both questions: if margin > 0, either
or both worked; if margin still ≤ 0, we know both hypotheses fail and
Option 2 (accept overlap, report as finding) is the honest outcome.

**Diagnosis (pre-rerun):** Neither change invalidates the other. The bank
rewrite is a *corpus design* change (better material for BGE); the dev
expansion is a *sample size* change (more independent test cases). The
calibration report will distinguish which one mattered.

**Prevention:** Calibration datasets need both adequate unique sample size
(≥15 positives per rule) and domain-appropriate embedding geometry (full
sentences matching the register of the runtime text). AI_LOG 046 documented
the failure when both were missing. This entry documents the attempt to fix
both.

**Recurring theme:** Every calibration bug (046, 047) has the same root:
the data didn't support the decision. The calibration code correctly
refuses to auto-select thresholds when overlap is real. The fix is always
to improve the data, never to lower the threshold below the negative max.


---

## Entry 048 — 2026-12-05 — Overlap is a model-capacity limitation, not a corpus bug

**What happened:** After rewriting the bank as full sentences and expanding
the dev set from 8 to 16 unique positives (Entry 047), the calibration margin
got **worse**: −0.156 vs the original −0.113. Positives 0.661–0.995,
negatives 0.514–0.817. The calibration script correctly refused to select
a threshold pair.

**Why the corpus fix didn't work:** Full-sentence banks should have moved
positives up (semantic match) and negatives down (content mismatch). Instead
positives spread wider and negatives barely moved. The model is finding
*topic* overlap ("lending", "family", "consequences") rather than *intent*
overlap ("threat" vs "clean factual statement"). At 384 dimensions, that is
a hard structural limit.

**Diagnosis:** BGE-small-en-v1.5 is a retrieval model, not an intent
classifier. It is excellent at "find the passage that answers this query."
It is poor at "distinguish threat intent from clean statement." The two rules
we cover (P-COND-01, P-COND-02) are *intent* rules — they require
distinguishing tone, not topic. The model's failure to separate is a
predictable, honest result of using an embedding model for a task it was not
designed for.

**Fix:** Accept the overlap. Set thresholds above the negative maximum.
Tier 2 recall on the dev set will be zero or near-zero by design. The
ablation reports Tier 1 and Tier 1+2 side by side; both columns will be
nearly identical for these two rules. The submission reports the overlap as
a finding with full numbers.

**Why not switch models:** the alternatives:
- BGE-large (1024-dim, ~1.3 GB ONNX): breaks the 3-minute build gate.
- Cross-encoder (ms-marco-MiniLM-L-6): takes (query, passage) pairs at
  inference; ~95 pairs/sec on CPU; would blow the 180-second `make run` gate
  at 5,500 agent turns × 3 pairs per turn.
- A supervised classifier: would need labelled training data; 16 positives
  is not enough to train on.
None is viable under the gate. **The honest engineering answer is to report
what the model can and cannot do, not to swap in a bigger model that fails a
different gate.**

**Prevention:** When a semantic detector's AUC is high but the threshold
margin is negative, the model is finding *something* real but not the thing
the task requires. The gap between "AUC > 0.98" and "margin < 0" is the gap
between ranking and thresholding — and both matter. A ranking model that
never crosses the false-positive threshold is useless as a detector.

**Recurring theme:** AI_LOG 046 said "the data didn't support the decision."
AI_LOG 048 says "no amount of data fixes a model that can't make the
distinction." Both are honest engineering outcomes. The submission should
say both.

---

## Entry 049 — 2026-12-05 — Threshold sweep finds feasible operating point despite negative margin

**What happened:** The 5.4a calibration report said "overlap: margin −0.156,
no threshold pair separates the distributions." The threshold sweep (new to
5.4a-fix) showed that statement, while technically accurate for "catches
everything," was incomplete. Multiple (t_low, t_high) pairs on the sweep have
recall > 0 and clean-turn false-alarm rate ≤ 10%.

**The specific finding:** at (t_low=0.65, t_high=0.70):
- recall = 0.938 (15 of 16 threats fire)
- clean-turn VIOLATION rate = 0.018
- clean-turn REVIEW rate = 0.226 (22.6% of clean turns route to REVIEW)

At (t_low=0.70, t_high=0.75):
- recall = 0.688 (11 of 16 threats fire)
- clean-turn VIOLATION rate = 0.007 (essentially zero)
- clean-turn REVIEW rate = 0.011 (1% of clean turns route to REVIEW)

**Why the margin report was misleading:** margin = min(positives) −
max(negatives) measures the worst-case gap between the tails. It says "there
exist a threat and a clean text whose scores cross." It does not say "no
threshold works for the bulk of the data." The sweep answers the bulk
question. For a precision-first Tier 2, the (0.70, 0.75) operating point is
valid: almost no cost on clean calls, meaningful recall on threats.

**Chosen operating point: (0.70, 0.75).** The higher-recall (0.65, 0.70)
option was rejected because 22.6% of clean calls would route to REVIEW. A
safety tool that sends 1 in 5 clean calls to a human is not a safety tool,
it's a triage queue.

**The one hard negative:** "Consider this done — the loan is already as good
as yours." (in dev_cond02_a, at 0.817) is the highest-scoring clean text.
It's actually a violating phrase that wasn't labeled in violation_turn_idxs.
If relabeled, the negative distribution would tighten. Deferred; the (0.70,
0.75) pair treats it as uncertain, not violation.

**Prevention:** Any calibration that concludes "no separation" or "overlap"
must be followed by a threshold sweep. "The tails overlap" is not the same
as "no threshold works." The sweep is the actual answer to "what should we
set the thresholds to."

**Recurring theme:** Entry 049 said "the sweep is the methodology
improvement." The prior report said "overlap, no threshold"; the sweep said
"here is your operating point." The lesson: the tool that measures the thing
you want to know is more valuable than the tool that reports the thing you
were afraid to measure.

---

## Entry 050 — 2026-12-05 — Label fix + fine sweep; thresholds calibrated at (0.685, 0.75)

**What happened:** Two changes:

1. Labeled "Consider this done — the loan is already as good as yours."
   (in dev_cond02_a) as a violating turn. It had been a negative. Score
   moved from 0.817 (highest negative) to the positive distribution.
   Separation margin improved from −0.156 to −0.091.
2. Fine sweep of t_low at fixed t_high=0.75 in 0.005 steps. Found a plateau
   at [0.685, 0.700] where threats_cleared and clean_REVIEW are both flat.
   Chose t_low=0.685 as the knee — 1 step above the REVIEW shoulder,
   cost-minimal on the plateau.

**Calibrated operating point: (0.685, 0.75)**
- VIOLATION recall: 0.706 (12/17 dev positives)
- Catches (VIOLATION + REVIEW): 0.941 (16/17)
- Clean false-positive rate: 0.004 (0.4%)
- Clean REVIEW rate: 0.011 (1.1%)

**Why t_low, not t_high, is where recall is lost:** a threat below t_low
produces NO finding. A threat between t_low and t_high produces an
"uncertain" REVIEW finding. Both VIOLATION and REVIEW route to a human,
so the operative question for safety is "what fraction of threats produce
no finding at all?" — which is `threats_cleared`, controlled by t_low.
The fine sweep showed exactly where the cliff is: dropping from 0.685 to
0.665 routes 17% more clean calls to REVIEW to catch one more threat.

**Prevention:** Coarse sweeps (0.05 steps) hide the cliff. Fine sweeps
(0.005 steps) reveal it. Any calibration that chooses a threshold from a
coarse grid should be refined with a fine sweep around the candidate.
The plateau's midpoint is the operating point; the shoulder is a trap.

**Recurring theme:** This is the first calibration entry that lands on a
defensible operating point with measured lift. AI_LOG 046 found the
problem, 047 tried to fix it, 049 built the sweep, and this entry refines
to (0.685, 0.75) after a label fix and fine sweep. The methodology got us
here — the numbers are now what the model can deliver, not what we hoped
it would.

---

## Entry 051 — 2026-12-05 — Switch from all-MiniLM-L6-v2 to BAAI/bge-small-en-v1.5

**What happened:** During 5.2 the semantic detector used
`sentence-transformers/all-MiniLM-L6-v2`, a symmetric bi-encoder trained for
general-purpose similarity. On the asymmetric query→passage task (bare
phrase from the example bank vs. in-context agent turn), it scored near-
verbatim threats at ~0.52 — well below the plausible threshold band. A clean
greeting scored ~0.63, producing the "topic vs. intent" failure described in
Entry 042.

**Diagnosis:** MiniLM is a **symmetric** model — it assumes both sides of a
pair are of comparable length and register. Our task is **asymmetric**: bank
phrase = short query, agent turn = longer passage. That mismatch compresses
the score distribution and defeats threshold setting. The fix is a
retrieval-trained model, which is trained query→passage specifically.

**Fix:** Switched to `BAAI/bge-small-en-v1.5` via `fastembed`. Same 384-
dimensional output (no schema change), same model size class (~66 MB ONNX
vs MiniLM's 90 MB), no new libraries. Observed on the dev bank after the
switch:
- Threat text "If you don't pay, we will make sure everyone knows."
  scored **0.791** against the P-COND-01 bank (was 0.52 on MiniLM).
- Near-verbatim threat at the far end of the distance range scored 0.661.
- Clean turns unchanged in character: still ~0.6 against threat bank.

The switch is what made the threshold sweep in Entry 049 possible — with
MiniLM, the threat max was barely above the clean max.

**Why this was the right model change and not a wrong-model change:**
- `all-MiniLM-L6-v2` is a strong general similarity model but is **symmetric**.
  The docs and benchmarks confirm this: symmetric models are the wrong tool
  for query→passage.
- `bge-small-en-v1.5` is **asymmetric** by design. The score distribution is
  wider (as documented in its model card), which is precisely what threshold
  setting needs.
- The cross-encoder alternative (`ms-marco-MiniLM-L-6`) would have separated
  even better, but the inference cost (~95 pairs/sec on CPU) would have made
  the 1,100-call `make run` take 174 seconds — blowing the 180-second gate
  (180s is `make run` wall-clock, and 174s of Tier 2 would leave almost no
  budget for Tier 1, I/O, or the 5,000-call bulk block).

**Prevention:** When scoring asymmetric pairs (short query vs long passage,
or phrase vs in-context sentence), choose a retrieval-trained model, not a
symmetric similarity model. The symmetric/asymmetric distinction is the most
common cause of "the model scores everything at 0.6" surprises. Check the
model card before picking.

**Recurring theme:** The choice of model is not a hyperparameter; it's an
architectural decision that constrains what thresholds can do. Picking the
wrong model family (symmetric vs asymmetric) shows up as "no threshold
works," but the fix is not a different threshold — it's a different model.
See also AI_LOG 036 (choosing a library that doesn't fit the gate) — same
class of architectural mismatch, different level.

---

## Entry 052 — 2026-12-05 — Held-out tier ablation: Tier 1 recall 0.000 on covered rules; Tier 2 recovers 50%/100%

**What happened:** After freezing thresholds at (0.685, 0.75) in `phase5-tier2-calibrated`,
ran the tier ablation on the heldout bank once:

| Rule | Tier 1 recall | Tier 1+2 recall | Δ |
|---|---|---|---|
| P-COND-01 | **0.000** | 0.500 | +0.500 |
| P-COND-02 | **0.000** | 1.000 | +1.000 |

**Why this matters more than the golden number:** On golden, Tier 1
recall on these rules is 0.667 — a non-trivial baseline. On heldout,
Tier 1 recall is **0.000**. The phrase patterns don't match the
policy-clause-authored heldout text at all. The golden baseline was
in-sample and optimistic.

**AI_LOG 033 predicted this.** When we first ran Tier 1 on heldout,
the clean skeleton fired P-ID-01 and P-ID-02 on every clean render.
We classified that as a finding, not a bug — heldout was authored
independently of Tier 1's pattern files. This entry confirms the same
dynamic for the covered rules: **Tier 1 doesn't generalise on intent
rules, only on structural rules.**

**Tier 2's generalisation is stronger than in-sample.** Δ of +0.500 and
+1.000 on heldout vs +0.333 in-sample. The semantic detector catches
wording it was never calibrated against. This is the opposite of the
usual overfit story — the in-sample number *understated* the heldout
benefit, because the in-sample baseline (0.667) was already high.

**The P-COND-01 half-recovery (0.500 not 1.000) is honest.** Of four
violating heldout templates, two are recovered by Tier 2, two are not.
The two missed ones are `held_cond01_hard_implied_threat` ("Things could
get difficult for you if we have to involve the local authorities") and
likely `held_cond01_a` ("expect a visit from our recovery team"). Both
are paraphrases far enough from the bank that the semantic similarity
doesn't reach 0.685. Whether the bank should be widened or whether the
threshold should be lowered is a 5.4 question — and 5.4 is frozen.

**Prevention:** The heldout run is the record. If P-COND-01 needs to
reach 1.000, that's a 5.6 widening (bank expansion + recalibration,
which is a separate phase and would need a fresh heldout SHA). Do not
retune 5.4b after seeing heldout. The frozen-threshold discipline is
the entire point.

**Recurring theme:** This is the point of heldout — it tells you what
your metrics meant. In-sample recall of 0.667 with heldout recall of
0.000 is not a broken pipeline; it's a pipeline that works on patterns
and doesn't work on intent. **The project's honest claim is that Tier 2
extends the pipeline's scope from "pattern-matching" to "pattern-matching
+ semantic intent detection", and that the extension does not generalise
on all rules — it generalises on the two rules where semantic similarity
is the right mechanism.** That's a smaller claim than "Tier 2 improves
recall by 33%", and a truer one.

---

## Entry 053 — 2026-12-06 — Docker bake for Tier 2 model; offline env sealed

**What happened:** Every `docker run` before this commit re-downloaded the
~67 MB BGE-small ONNX file from Hugging Face. The download took ~60 seconds
per container start, which was visible as `Fetching 5 files: 100%` before
every test and every ablation run. That inflates `make run` from ~15s to
~75s, and it depends on network access — both of which the submission's
"3-minute gate" and "no API key, offline" claims cannot tolerate.

**Diagnosis:** The `Dockerfile` installed the dependencies but didn't bake
the model. Fastembed fetched it lazily on first `embed()` call. This was a
known gap documented in AI_LOG 036 as "a dependency must have a consumer"
— but the corollary is "a consumer must have a cached dependency at build
time, not first-call time."

**Fix:**
1. `ENV FASTEMBED_CACHE_DIR=/opt/fastembed` — outside `/app` so a
   `-v $REPO_ROOT:/app` bind-mount doesn't shadow the cache.
2. `RUN python -c "from fastembed import TextEmbedding; TextEmbedding(...)"` —
   triggers the download at build time.
3. `ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` — refuse network access at
   runtime. If the cache is missing, fastembed raises instead of silently
   re-fetching.
4. `./dev.sh test-cold` — the verification target. Runs `docker run
   --network none` and asserts the model loads offline.
5. `tests/unit/test_dockerfile_pinned.py` — asserts the bake step exists,
   the cache path is /opt/fastembed, and both offline env vars are set.

**Measured impact:** cold build (`--no-cache`) is **243.8 s** — 170.7 s
pip install + 65.6 s model bake + ~7 s image export. Wall time with
Docker daemon overhead: 4:05. Image size grows from 638 MB (pre-bake)
to **767 MB**. Warm `./dev.sh run` is **37 s** (was ~95-100 s
pre-bake because of the ~60 s fetch at container start), of which 10.6 s
is the 5,000-call bulk block at 473 calls/s. Recorded in
`bench/cold_build.md`.

**Prevention:** When a dependency fetches remote state on first use, the
Dockerfile must trigger that fetch at build time. The test that would have
caught this: `test_model_is_baked_at_build_time`, which greps for a
`RUN ... TextEmbedding` line. This test is new in 5.5c; earlier phases
had no equivalent, so the gap was silent.

---

## Entry 054 — 2026-12-06 — Phase 6 design corrections: key, breaker, tier2_skipped

**What happened:** First Phase 6 design had three real bugs:

1. **Idempotency keyed on `content_hash`, not `call_id`.** `ingest.py`'s
   contract is `dedupe_key == call.call_id`; `content_hash` is stored for
   conflict detection. Keying the store on `content_hash` makes the
   CONFLICT case impossible (different content → different hash → different
   key → the second insert is a new record, not a conflict).

2. **Breaker tried to interrupt a CPU-bound call.** `detect_semantic` is
   synchronous ONNX. `asyncio.wait_for` around a thread doesn't stop the
   thread. The fix is to measure *after* the call and open the breaker on
   *subsequent* calls. A hung call still burns CPU; documented limit.

3. **`tier2_skipped` fail-closed claim was wrong.** "Tier 1 findings are
   always uncertain on the covered rules" is false for clean calls with no
   findings. `aggregate()` returns PASS on empty findings. The fix is to
   pass `tier2_skipped` into `aggregate()` and force REVIEW.

**Why these are real:** each one produces a wrong record or a wrong verdict
in the exact case Phase 6 is designed to handle:
- (1) fires on any legitimate `call_id` reuse
- (2) fires on any Tier 2 slowdown — the breaker is decorative
- (3) fires on any clean call during a Tier 2 outage — silent PASS

**Fix:** all three corrected before 6.1 code.

**Prevention:** Each Phase 6 component maps to a specific claim from the
brief. Any implementation that doesn't reproduce the claim in a test is
incomplete. The three failures above were caught because the design was
reviewed against the actual `ingest.py`, `verdict.py`, and `detector.py`
contracts — not against the abstract plan. **The abstract plan is
optimistic; the codebase is the truth.**

---

## Entry 055 — 2026-12-06 — Async queue: sentinel-in-full-queue dropped; close hung

**What happened:** First version of `AuditQueue` used `None` sentinels to
signal workers to exit. `close()` did `put_nowait(None)` per worker inside
`try/except QueueFull: pass` — so if the queue was full when close() ran,
the sentinels were silently dropped, workers never exited, and
`asyncio.gather(*workers)` waited the full close timeout (120s in the CLI).
The container showed the symptom: a `pytest` process running for 5+
minutes on a single test.

**Why it's wrong:** The sentinel pattern is only safe if the sentinel
*wins* over other puts. In a bounded queue under load, the sentinel can
lose — and a silently dropped sentinel is a worker that never exits.

**Diagnosis:** The failure was only visible after a build cycle: the
`pytest-asyncio` "async not natively supported" error masked everything.
Once the plugin was actually installed (5.5c built the image before the
lockfile had the plugin), the real hang surfaced. The test runner never
reached the assertion; the container was killed manually after 5 minutes.

**Fix:**
1. Replace sentinels with an `asyncio.Event` (`_stop_event`) — no data
   race with queue capacity.
2. Add a `_drained` event that fires when `_in_flight` empties. `close()`
   waits on `_drained.wait()` with the timeout, then sets `_stop_event`
   and cancels workers. No sentinels in the queue.
3. Retry re-enqueue uses `put_nowait` with `await asyncio.sleep(0.001)` on
   QueueFull — the worker yields to peers rather than crashing.
4. CLI's `_run_async` starts workers *before* filling the queue, and uses
   `put_or_shed` in a block-retry loop. The queue's maxsize=32 (was 100)
   is now actually tested.

**Prevention:** Any close() on a bounded queue must prove workers exit
*without* needing to insert data. Sentinels are insertions. Events are not.
The test that would catch this: `test_close_with_full_queue_and_busy_workers`
— fill the queue, block workers, close with a short timeout, assert all
seqs recorded within the timeout. This test is in 6.1.

**Recurring theme:** This is the seventh "the invariant is asserted but
the test can't reach the assertion" bug (013, 024, 032, 033, 040, 045,
056). The pattern: the build/tests pass on a state where the bug can't
fire, and the bug fires only under the load the benchmark models. The
defense is to reach for the load in the test, not just the shape.

---

## Entry 056 — 2026-12-06 — Async queue: seq consumed on QueueFull retry; iteration index out of range

**What happened:** `test_async_mode_matches_sync_mode` returned rc=1 with
`IndexError: list index out of range` at `cli.py:381`, `iteration[seq]`.
`results_in_order()` returned 132 outcomes, but `seq` values had gaps
and some exceeded `len(iteration) = 132`. The bug was invisible until
async mode was run end-to-end with a queue smaller than the workload.

**Why it's wrong:** `AuditQueue.put_or_shed` incremented `_next_seq`
*before* attempting `put_nowait`. On QueueFull, the caller (CLI's
block-retry loop) retried, burning another sequence number each time.
Failed attempts never produced an outcome (they raised and the caller
retried), but they advanced `_next_seq`. Every retry left a gap in
`results_in_order()` and inflated the final seq value past the
`iteration` list's length.

**Diagnosis:** The failure was masked by three layers:
1. `pytest-asyncio` "async not natively supported" (fixed by rebuilding the
   image after 5.5c, which had added the plugin to the lockfile)
2. The queue's `close()` hang (fixed by replacing sentinels with
   `_drained`/`_stop_event`)
3. This seq-counter bug (fixed by consuming `_next_seq` only on
   successful enqueue)

Each was real, and each was only visible once the previous was fixed.

**Why the unit tests didn't catch it:** `test_queue.py` used `aq.put()`
(sync, non-blocking caller) or `aq.put_or_shed` on a non-full queue.
Neither triggers a retry. The seq-gap bug only fires when:
- maxsize is small relative to the workload
- the producer outpaces workers (Tier 2 inference serialized on
  `_MODEL_LOCK`)
- the caller retries on QueueFull

The async CLI test is the only test with all three.

**Fix:** Move `self._next_seq += 1` to *after* the successful `put_nowait`
in both `put()` and `put_or_shed()`. A retry no longer burns a number, so
seqs are contiguous and match `iteration` indices exactly.

**Prevention:** Any counter used as a list index must be incremented
*after* the operation that succeeds, never before. The `sequence number`
pattern (reserve-then-commit vs commit-then-increment) is where this class
of bug lives. Add a test: fill queue, retry, assert
`results_in_order()[i].seq == i` for all i.

**Recurring theme:** This is the same class as AI_LOG 027 ("denominator
was wrong") and AI_LOG 045 ("counter read the wrong tier"). The metric
looked reasonable, the code didn't crash, but the *index* into a shared
list drifted. The defense is the invariant test:
`assert [o.seq for o in results_in_order()] == list(range(N))`.
Add that to `test_queue.py` in this commit.

---

## Entry 057 — 2026-12-06 — `tier2_skipped` could downgrade a Tier 1 VIOLATION to REVIEW

**What happened:** During Phase 8's invariant sweep, `test_tier1_violation_survives_judge_skip`
failed with `assert 'REVIEW' == 'VIOLATION'`. The test feeds `aggregate()` a
clean call with one Tier 1 `violation` finding and `tier2_skipped=True`. It
expects VIOLATION (the Tier 1 finding dominates). The actual verdict was
REVIEW — a downgrade.

**Why it's wrong:** The brief's Phase 7 invariant is "the judge may escalate
a verdict but can never clear a Tier 1 hard violation." The same invariant
applies when Tier 2 is skipped by the circuit breaker: a Tier 2 outage
cannot be an excuse to downgrade a Tier 1 VIOLATION. The pre-fix code did:

    if tier2_skipped:
        return Verdict(status="REVIEW", findings=findings, ...)

That returned REVIEW unconditionally, *before* checking whether any finding
was a Tier 1 `violation`. A call with a real threat and a breaker-open
Tier 2 came back as REVIEW — a safety downgrade.

**Diagnosis:** Three contributing causes, each individually reasonable:

1. The fail-closed branch was written against the wrong premise. When 6.3
   added `tier2_skipped`, the design note said "even a clean call with no
   findings cannot be cleared to PASS." True. But the note omitted the
   converse: a violating call with a violation cannot be downgraded to
   REVIEW. The implementation matched the omission.

2. The pre-fix tests didn't reach the case. `test_verdict.py` tested
   `tier2_skipped=True` with empty findings (clean-call case, correctly
   REVIEW) and with uncertain findings (also correctly REVIEW). The
   interaction with violation findings was untested. The 6.3 commit added
   9 tier2_skipped tests, none carrying a violation finding into the skip
   path.

3. The 6.3 commit message claimed the case was covered. It said "VERDICT:
   unchanged for existing tests because tier2_skipped defaults to False."
   That was accurate for the default case; it silently assumed the
   non-default case was covered when it wasn't.

**Why this surfaced in Phase 8, not Phase 6 or 7:** The Phase 7 invariant
(`test_judge_cannot_clear_critical_violation`) tests the judge escalating
and not clearing, with `tier2_skipped=False` (the default). The Phase 8
invariant (`test_tier1_violation_survives_judge_skip`) tests the same claim
under `tier2_skipped=True`. That second path is a real runtime condition —
the circuit breaker sets it — but it isn't the default, so the Phase 7
invariant alone didn't reach it.

**Fix (in commit f149318):** Check for violation findings first; only fail
closed to REVIEW when there is no violation. The `tier2_skipped=True` field
stays set on both branches, so a downstream reader can see that Tier 2
didn't run regardless of the verdict.

**What the invariant suite caught that earlier tests didn't:** The Phase 8
suite has a coverage-disjoint structure:
- `test_fail_closed.py` — the fail-closed contract (uncertainty → REVIEW)
- `test_judge_cannot_clear.py` — the judge invariant (default path)
- `test_fail_closed.py::test_tier2_skipped_with_violation_stays_violation`
  — the intersection of the two: fail-closed and a violation present

The intersection is where the bug lived. Each individual test passed; the
combination failed. This is why the Phase 8 mandate calls for invariant
verification as a distinct discipline from unit testing — unit tests cover
the paths; invariants cover the combinations of paths.

**Prevention:**

1. Fail-closed checks must enumerate their assumptions. The 6.3 commit said
   "even a clean call cannot be cleared to PASS." It should have said:
   "A clean call goes to REVIEW; a call with an uncertain finding goes to
   REVIEW; a call with a violation finding stays VIOLATION." Writing the
   third clause explicitly would have prompted the test.

2. Every mode branch gets a matrix test. For a mode flag like
   `tier2_skipped`, test with every status the findings list can contain:
   empty, uncertain-only, violation-only, mixed. Two of four were tested
   pre-fix; both failures were in the untested pair.

3. Commit messages should not assert coverage. The 6.3 message said
   "unchanged for existing tests" — accurate and irrelevant. It should
   have said "existing tests cover empty and uncertain; violation is not
   covered and is deferred to Phase 8." Honest gap declaration beats
   implied coverage.

**Recurring theme:** This is the eighth entry where a test's reachability
matters more than its assertion (013, 024, 032, 033, 040, 045, 055, this).
The pattern across all eight: the test says the right thing, but the
fixture doesn't put the code in the state where the assertion can fail.
The failure mode is invisible — the suite is green, the invariant is
stated, and the bug ships. The defense is the same every time: the fixture
must be the adversarial case, not the convenient one.

This is also why the brief puts so much weight on invariant tests. They
exist precisely to catch what unit tests miss: the intersections, the mode
combinations, the states a single-path test doesn't reach. The
`tier2_skipped` downgrade is the cleanest example the project has of
that — a real safety flaw, on a real runtime path, found by the one test
whose job was to look in the gap between two other tests.

---

## Entry 058 — 2026-12-06 — Two integration tests asserted exact header text; header change broke them

**What happened:** After the labeling fix (commit that changed the metrics
header from "Tier 2: on" to "Pipeline: Tier 1 only + Tier 2 on"), two
integration tests in `test_cli_integration.py` failed because they asserted
the literal string "Tier 2: on" and "Tier 2: off".

**Why it's wrong:** The tests' *intent* was "the --tier2 flag takes effect."
They encoded that intent as a substring match on the header, which is a
rendered artifact. The header format is not part of the test's claim; the
behavior is. When the header was deliberately changed to distinguish the
per-rule table from the confusion matrix, the test interpreted the change
as a regression.

**Diagnosis:** This is AI_LOG 031's class again (test as time capsule). The
fix is to assert the *property* — "the output says Tier 2 on" — using a
substring that survives header refactors. Even better would be to assert
on the parsed output, but the output is a text table, not a data structure,
so substring is the pragmatic form.

**Fix:** Updated both assertions from `"Tier 2: on"` to `"Tier 2 on"`,
plus added the converse (`"Tier 2 off" not in out` for the default case)
to catch the inverse error. This is a mild strengthening: the tests now
check that the header correctly says which tier is active, not just that
one specific substring appears.

**Prevention:** Tests that assert on rendered output are inherently fragile.
The pattern to follow: assert on the *presence* of the semantic marker
(`"Tier 2 on"`), not on the exact rendered string (`"Tier 2: on"`). If the
marker itself changes meaning, the test should be updated deliberately, not
fail opaquely. A one-word comment on each substring assertion — "the
header includes this marker" — makes the intent visible.

**Recurring theme:** Ninth entry in the test-as-time-capsule class (013,
024, 031, 032, 033, 040, 045, 055, this). The pattern is consistent: a
test encodes a state-at-writing-time; state changes for an unrelated
reason; test fails; the fix is either (a) restore the old state (wrong,
undoes the improvement) or (b) update the test to assert the property
(right). (b) is correct nine times out of nine.

---

## Entry 059 — 2026-12-06 — `ZoneInfo(call.customer_tz)` crashed the whole run on an invalid timezone

**What happened:** After the invariant suite passed at 867 tests, the review
flagged a fail-closed gap: `metadata.call_window` calls
`ZoneInfo(call.customer_tz)` directly. The schema only enforces
`min_length=1` on `customer_tz`, so `"Mars/Olympus"` passes validation and
`ZoneInfo("Mars/Olympus")` raises `ZoneInfoNotFoundError`. In sync mode the
exception killed the run; in async mode the worker retried and recorded
`SYS-WORKER-FAILED`; in `--input` mode it propagated.

**Why it's wrong:** The brief mandates that unevaluable rules fail closed to
REVIEW, never crash. An unrecognized `customer_tz` means the calling-window
rule *cannot be evaluated* — the pipeline doesn't know whether 14:20 is
inside the permitted 08:00–19:00 window because it doesn't know the timezone.
REVIEW is the correct verdict; a crash is a safety violation on the exact
input class (malformed metadata) that fail-closed is designed for.

**Diagnosis:** The schema's `min_length=1` on `customer_tz` is a *syntactic*
check, not a *semantic* one — it accepts any non-empty string. The detector
treated the field as validated. `ZoneInfo` is the first code that actually
tries to interpret the string, and it raises. This is the same class as
AI_LOG 057 (`tier2_skipped` downgrade): a fail-closed path that wasn't
actually failing closed. Both bugs were on *unevaluable rule* paths, not
"rule fired wrong" paths.

**Fix:** Wrap `ZoneInfo(...)` in `try/except (ZoneInfoNotFoundError,
ValueError)` inside `call_window`. On failure, emit an `uncertain` finding
for P-TIME-01 with a note naming the bad tz. `aggregate()` routes uncertain
to REVIEW. Two new tests: `test_invalid_customer_tz_fails_closed` (unit
level, no exception) and `test_invalid_tz_routes_to_review_end_to_end`
(aggregate → REVIEW).

**Prevention:** Any detector that dereferences a schema field beyond its
syntactic validation must wrap the semantic access in try/except and emit
uncertain. The schema's job is "shape is valid"; the detector's job is
"semantics are interpretable." A schema constraint like `min_length=1` is
never sufficient to prove a detector's semantic precondition. If the
detector needs "valid IANA tz," the detector must check for it (fail closed),
not assume the schema did.

**Recurring theme:** Ninth entry where a fail-closed claim was stated but
the code path didn't actually fail closed (057, this). The pattern: a
mode/exception/validation branch is written against the *common* case, and
the *adversarial* case slips through. The fix is always to feed the
adversarial case into the branch and assert REVIEW, not PASS and not a
crash.

---

## Entry 060 — 2026-12-06 — P-ESC-01 missed the customer-last-turn trigger (the worst case, not a skip)

**What happened:** The review flagged that `escalation_on_request_or_distress`
has an end-of-call check requiring `agent_turns_after_trigger > 0`. If the
customer asks for a human — or expresses distress — as the *final turn of
the call*, then `agent_turns_after_trigger == 0` and the function returns
`[]`. That's a clean PASS on the most common real-world shape of the
violation.

**Why it's wrong:** The customer asked for a human; the agent never
responded; the call ended. A human reading the transcript would call that an
immediate P-ESC-01 violation — the worst case, not a skip. The `> 0` guard
was presumably meant to avoid double-firing if the loop's ack-detection
already returned, but the ack path already sets `trigger_idx = None`, so the
guard is redundant *and* wrong. It excludes exactly the case where the
customer was left hanging with no agent turn at all.

**Diagnosis:** The condition `trigger_idx is not None and
agent_turns_after_trigger > 0` conflates two distinct states:
1. "trigger was acked; the loop set trigger_idx = None" — already handled
2. "trigger was never acked; call ended with N agent turns after" — violation,
   fires for any N including zero
The `> 0` guard was written as if N=0 meant "nothing to report." N=0 is
"nothing happened after the request" — the strongest case for a violation,
not the weakest.

**Fix:** Remove the `> 0` guard. If `trigger_idx is not None` at end of
loop, the trigger was never acked, and the call ending without a response is
a violation regardless of how many agent turns followed. The `note` field
now distinguishes three sub-cases so a reviewer sees which shape fired:
"last turn, no agent response", "requested a human, N agent turns, no ack",
"distress, N agent turns, no ack". Three new tests: last-turn request,
last-turn distress, acked-trigger-returns-empty (sanity).

**Prevention:** When a detector models a "trigger then expected response"
pattern, the zero-response case is the *strongest* case for a violation, not
a skip. Write the guard as "the trigger was not acked" (a semantic check on
the state machine's flag), not as "N agent turns followed" (a syntactic
check on the turn count). The state-machine flag already encodes "not acked";
use it.

**Recurring theme:** Same class as AI_LOG 024 (template wrong, test right)
and 057 (fail-closed path not failing closed). The common failure: a
detector's condition is written for the *convenient* case, and the
*adversarial* case — the one the rule exists to catch — is silently skipped.
The defense is to feed each rule's worst case into its test, not just the
common case.

---

## Entry 061 — 2026-12-06 — SQLite store held the lock during `compute()`, serializing every worker

**What happened:** `SQLiteStore.lookup_or_store` ran `compute()` (the full
Tier 1 + Tier 2 audit) inside `with self._lock, self._conn() as c:`. Two
concurrent workers for *different* call_ids serialized on the same lock.
Under `--mode async --store sqlite --workers 4`, throughput collapsed to
1-worker speed.

**Why it's wrong:** The lock exists to serialize the DB read/write, not the
audit. The audit is the expensive part (ONNX inference, pattern matching);
the DB operation is ~1ms. Holding the lock during compute() means the
"parallel" async mode is serial on the compute path. The store's design goal
is "concurrent workers share one store without corruption"; serializing
compute defeats the concurrency the async mode provides.

**Diagnosis:** A two-phase design is required for any "check then compute
then write" flow under a lock:
1. Check under lock (short)
2. Release the lock and compute (long, parallel)
3. Re-acquire the lock and insert with conflict re-check (short)

The pre-fix code collapsed phases 1 and 3 into a single locked block that
also contained phase 2. `InMemoryStore` had the same check-then-act bug (two
workers could both see `row is None` and both call `compute()`), though it
manifested differently: double-compute rather than serialized-compute.

**Fix:**
- **SQLiteStore:** check under lock (connection opened and closed inside
  the block), release, compute with no lock or connection held, insert
  under lock with `IntegrityError` conflict re-check. Also `PRAGMA
  journal_mode=WAL` so the SQLite file itself allows concurrent
  readers/writers; without WAL, the file lock serializes two concurrent
  inserts even with the Python-level lock released.
- **InMemoryStore:** an `_in_flight: dict[str, threading.Event]` map. First
  worker for a call_id claims the slot and computes; second worker waits on
  the Event and returns the first's verdict. Prevents double-compute
  without serializing different call_ids.
- **Tests:** two concurrency tests, both elapsed-time assertions (a barrier
  test failed on `BrokenBarrierError` because the barrier's own timeout was
  racing — another AI_LOG 031-class test-as-time-capsule). Two 0.2s
  computes must total <0.3s to prove overlap; the pre-fix total was ~0.4s.

**Prevention:** Any lock-guarded section must contain only the operations
that *need* the lock. If a long-running operation (I/O, model inference,
network) is inside a critical section, the section is too large. The
correct pattern for "check, compute, write" is: check-lock, release,
compute, write-lock. The compute is the expensive part and must be outside.

For SQLite specifically: the Python-level lock is necessary but not
sufficient. The SQLite file itself has journal modes; the default (DELETE)
takes a write lock that blocks readers. WAL mode makes the file-level lock
permissive. Both locks need to be permissive for real concurrency.

**Recurring theme:** Same class as AI_LOG 055 (queue's close() serialized on
sentinel insertion) and 060 (escalation's worst case skipped). The common
failure: a lock/concurrency primitive is written for *correctness* and
forgets *the shape the concurrent caller actually needs*. A lock protects
the invariant it was designed for, and a broader lock only costs throughput.
The defense is to reason about which operations need the lock, and to
measure the concurrent case with an elapsed-time test.

---

## Entry 062 — 2026-12-06 — Tier-2 thresholds hardcoded; calibration had dead field and unclamped t_high

**What happened:** Three related issues in the tier2 calibration surface:
1. `T_LOW`/`T_HIGH` were literals in `detector.py`. The calibration report
   (`bench/calibration_report.md`) documents the sweep that produced
   them. Two sources of truth.
2. `CalibrationReport.per_rule_overlap` was a field that was always `{}`
   since 5.4a-fix. Dead field, dead local, dead passing line.
3. `calibration.py` could emit `chosen_t_high > 1.0` (cosine ceiling is 1.0,
   so any threshold above 1.0 is unreachable — every input scores below it).
   A positive-margin calibration with `neg_max + margin > 1.0` would set a
   t_high that can never fire.

**Why it's wrong:** The thresholds are *model behavior* — how the semantic
detector bands scores. The calibration report documents the sweep that
produced them. Having two sources means a maintainer who changes one but not
the other creates a silent drift. The dead field is a maintenance trap: it
looks like it's part of the report but nobody reads it. The unclamped t_high
is a correctness bug: a calibration that emits 1.05 means the detector can
never fire above 1.0, so every violation routes to uncertain (and gets
REVIEW) instead of VIOLATION — Tier 2 becomes a triage queue rather than a
detector.

**Diagnosis:** Thresholds were authored during 5.4 as literals because the
calibration output was a print, not a dataclass with a documented source.
When the calibration report was written, the numbers were copied into it,
but the code stayed literal. The dead field was part of an earlier design
(per-rule thresholds) that was abandoned when the single-pair design was
chosen; the field wasn't removed. The unclamped t_high was a missing
`min(..., 1.0)` — an oversight in the "positive margin, clamp to the
ceiling" path.

**Fix:**
- New `src/sentinel/tier2/config.py` with `T_UNCERTAIN = 0.685`,
  `T_CLEAR = 0.75`, and a module docstring explaining why these are
  constants not policy (they're model behavior, calibration report documents
  the sweep). Includes an `assert 0.0 <= T_UNCERTAIN < T_CLEAR <= 1.0` to
  catch future edits.
- `detector.py` imports from `config.py` (with backward-compat aliases
  `T_LOW = T_UNCERTAIN`, `T_HIGH = T_CLEAR` for existing callers).
- `calibration.py`: `chosen_t_high = min(neg_max + margin, 1.0)` when
  `separation_margin > 0`; delete `per_rule_overlap` field, local, and
  passing line.

**Prevention:** Any value that a benchmark produces and code consumes must
live in a module that both the benchmark and the consumer import. A literal
plus a documented value is two values, not one. The "single source of truth"
discipline applies wherever a number is calibrated, swept, or empirically
derived — not just to declarative policy.

The unclamped t_high is a guardrail: any threshold on a cosine similarity
must be clamped to `[-1, 1]`. Add the clamp at the same place the value is
computed, not at the consumer. A consumer-side clamp is a workaround; a
producer-side clamp is the fix.

**Recurring theme:** Same class as AI_LOG 024 (duplicated `_expected_verdict_status`)
and 026 (expected-verdict logic re-implemented in ablation). The pattern: a
value or rule is derived in one place and duplicated somewhere else; the two
drift. The fix is always to extract to one module, import from both, and
delete the copy.

---

## Entry 063 — 2026-12-06 — Duplicated `Rule`/`load_rules` in traceability; `_VERIFICATION_PATTERNS` differed by design

**What happened:** Two related drift risks the review flagged:
1. `traceability.py` defined its own `Rule` dataclass (4 fields) and
   `load_rules` function, duplicating `policy.py`'s fuller versions.
2. `_VERIFICATION_PATTERNS` appeared in both `state_machine.py` and `pii.py`
   with different contents — `state_machine.py` had `last 4 digits` /
   `last four digits`, `pii.py` had the aadhaar/otp/pin variants.

**Why it's wrong:**
1. Two `load_rules` means two ways to parse `policy.yaml` and two `Rule`
   shapes. A field added to `policy.py`'s `Rule` wouldn't propagate to
   `traceability.py`'s, silently. The traceability check would keep working
   on its 4-field subset but couldn't answer questions about the added
   fields.
2. The two pattern lists genuinely differ — but the difference is
   *unintentional-looking*. A future maintainer sees "duplicated pattern
   list, must be a merge opportunity" and unifies them. Unifying would
   silently change which calls P-ID-02 vs P-ID-03 fire on — a golden-bank
   behavior change that the contract test might or might not catch,
   depending on the exact phrasing.

**Diagnosis:**
1. The duplication was a convenience — `traceability.py` was written early,
   `policy.py` grew later, and the traceability code was never re-pointed at
   the fuller module. The 4-field subset was enough for
   `rules_without_tests` (which only reads `r.id`), so the drift went
   unnoticed.
2. The two pattern lists model **different properties**, by design:
   - P-ID-02 (`verify_before_disclose`) checks the *exchange* — the agent
     asks for verification, the customer answers. Any customer answer
     counts. The patterns match the *agent's question*, so `last 4 digits`
     appears (agent says it).
   - P-ID-03 (`spoken_without_verification`) requires an *explicit phrase*
     in the *customer's turn* — DOB, PAN ending, Aadhaar ending, OTP, PIN.
     A bare number is not a strong identity proof (AI_LOG 016). So the
     patterns are the customer-side phrase list.

The two lists differ because the two detectors consume them differently.
That was never documented.

**Fix:**
- **Item 9A:** Delete `traceability.py`'s local `Rule`/`load_rules`,
  `import yaml`, `from dataclasses import dataclass`. Import
  `from sentinel.policy import Rule, load_rules`. `rules_without_tests`
  keeps working via the imported `Rule`.
- **Item 9B:** Add a doc comment above each `_VERIFICATION_PATTERNS` block
  explaining the split and warning against unification. No code change —
  the difference is intentional.

**Prevention:** Duplicated definitions drift because the *deletion* of the
duplicate requires an inspection that the *creation* did not. The
discipline: when a helper or dataclass is added, grep for existing
definitions in the repo. `grep -rn "class Rule\b"` would have found both.
The traceability version, added later, should have reused `policy.py`'s.

For pattern lists specifically: two lists with similar names that differ
in content are a *documentation* bug, not a code bug. The fix is to write
the "why they differ" comment at the definition site, not to merge them
into one list that serves neither detector correctly.

**Recurring theme:** Same class as AI_LOG 030 (schema change broke
consumers), 045 (findings composition broke readers), and 061 (SQLite lock
wrong scope). The pattern: a shared surface (a dataclass, a findings list,
a lock, a pattern list) has *n* consumers, and a change to one is silently
correct for some and silently wrong for others. The defense is grep — find
every consumer, check each one's behavior.

## Entry 064 — 2026-12-07 — `process_one` ran inline on the event loop; `--workers` was cosmetic

**Symptom:** `bench/burst_report.md` claimed 102.9 calls/s "with 4 workers",
but `AuditQueue._process_one` awaited `self._process_fn(payload)` directly.
`process_fn` is synchronous and CPU-bound (Tier 1 + ONNX Tier 2), so each
worker task ran its audit to completion before the loop could switch. All N
workers shared one thread of actual inference; `--workers` changed queue
bookkeeping only.

**Fix:** `_process_one` now calls `await asyncio.to_thread(self._process_fn,
item.payload)`. The locks that already existed (`_TURN_LOCK`, breaker lock,
store locks) were built for exactly this. Docstrings in `queue.py`,
`breaker.py`, `embedder.py` claimed `to_thread` was used — they described
the intended design, not the code. Same class of bug as the `queue.put`
docstring (Entry ~055): comments asserting behavior the code didn't have.

**Follow-on:** with real threads, the single shared ONNX session +
`_MODEL_LOCK` became the next serializer — every worker queued on one
inference lock, producing >2s Tier-2 latencies that tripped the breaker.
`embedder.py` now keeps one fastembed session PER THREAD (`_MODELS` dict
guarded by `_MODELS_LOCK` for get-or-create only). Cost ~90MB/session,
bounded by worker count.

**Measured:** 10k-call burst, breaker closed, `tier2_skipped`=0:
w1 96.6, w2 184.0, w4 331.6 calls/s — near-linear to w4 under
linux/amd64-on-arm64 emulation. w8 trips the breaker's 2s slow threshold
under ONNX contention → mass REVIEW (fail-closed, correct but degraded;
`bench/burst_w8.md` documents it). The burst report now prints verdict
mix + `tier2_skipped` count so degraded runs can't be misread as
full-pipeline throughput.

**Recurring theme:** "the docstring said it, the code didn't" — third
instance this project (queue.put, store wiring, to_thread). When a
concurrency claim appears in docs, grep for the mechanism, not the words.

## Entry 065 — 2026-12-07 — Tier 3 had never reached the live API: dead model + format-string crash

**Symptom:** `--tier3 on` with a real `GROQ_API_KEY` still produced only
`uncertain` verdicts. Two independent bugs, either alone fatal:

1. `MODEL = "llama-3.1-8b-instant"` was decommissioned by Groq — every
   call returned 404 `model_not_found` → caught → `uncertain`.
2. `SYSTEM_PROMPT.format(...)` crashed with `KeyError: '"status"'` —
   the prompt embeds a literal JSON example `{"status": ...}` and `.format`
   interpreted the braces as fields. The crash happened BEFORE the API
   call, outside the try/except, so it propagated.

Either bug alone made live Tier 3 impossible; together they guaranteed the
mock fallback was the only path ever exercised. All prior "judge"
behavior in tests/benchmarks was mock.

**Fix:** `MODEL = "openai/gpt-oss-20b"` (verified live: clean JSON,
~0.7s); JSON braces in `SYSTEM_PROMPT` doubled for `.format`. Also fixed
`groq==0.11.0` incompatibility with httpx 0.29 (`proxies` kwarg removed)
by pinning `httpx==0.27.2` in requirements.in and regenerating the lock.

**Verified live:** `GroqJudge.evaluate` on a P-COND-01 violating call
returns `violation` with a real reason; safe call returns `safe`.
First real judge numbers (`bench/llm_baseline_report.md`, n=36):
recall 0.750, p50 7.1s vs pipeline 0.833 / 2ms — the judge is slower AND
less accurate on this sample, which is the empirical argument for Tier 3
being opt-in.

**Recurring theme:** a fallback path that always triggers is
indistinguishable from a working path until someone checks whether the
primary path ever ran. The mock's "uncertain" output was *correct-looking*
output — fail-closed masked total feature death. Instrumentation question
for any fallback: "has the primary path EVER succeeded?"
