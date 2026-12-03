"""Tier 1 detectors.

Importing this package registers every detector via the @detector decorator.
Each phase 2.2-2.5 adds its module to the import list below so the registry is
fully populated whenever `import sentinel.tier1` runs.
"""

from . import state_machine  # noqa: F401

# 2.3: from . import phrases, pii
# 2.4: from . import metadata
# 2.5: from . import asr
