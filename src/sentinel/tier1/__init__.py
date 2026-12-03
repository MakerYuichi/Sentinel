"""Tier 1 detectors.

Importing this package registers every detector via the @detector decorator.

The order matters: `registry` is imported first so the decorator exists before
any detector module imports it. Each phase 2.2-2.5 adds its module to the
list below. The `# noqa: F401` markers exist because these imports are
side-effect-only (they register detectors); nothing is re-exported.
"""

# registry MUST come first — every detector module imports @detector from it.
# Importing registry here (not just relying on the detector modules) guarantees
# it is fully initialized before any of them run.
from . import registry  # noqa: F401

from . import asr, metadata, phrases, pii, state_machine

# 2.4: from . import metadata
# 2.5: from . import asr
