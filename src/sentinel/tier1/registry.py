"""Explicit detector registry.

Detectors are pure functions with signature (Call, ParamsModel) -> list[Finding].
Registration happens via the @detector("dotted.name") decorator. The registry
is populated when the module defining the detector is imported; tier1/__init__.py
imports every detector module so registration is guaranteed by importing the
package.

Why not importlib: resolving 'tier1.state_machine.greeting_includes_disclosure'
from policy.yaml at runtime means a typo (or hostile policy file) imports anything.
An explicit registry rejects unknown names at startup with a clear error listing
the known ones.
"""

from __future__ import annotations

from typing import Any, Callable

from sentinel.findings import Finding
from sentinel.schema import Call

Detector = Callable[[Call, Any], list[Finding]]
_REGISTRY: dict[str, Detector] = {}


def detector(name: str) -> Callable[[Detector], Detector]:
    """Register a detector under *name*. Name is dotted (module.function)."""
    if not name or "." not in name:
        raise ValueError(f"detector name must be dotted (module.function), got {name!r}")

    def wrap(fn: Detector) -> Detector:
        if name in _REGISTRY:
            raise ValueError(f"duplicate detector name: {name!r} "
                             f"(already registered by {_REGISTRY[name].__module__})")
        _REGISTRY[name] = fn
        return fn

    return wrap


def get(name: str) -> Detector:
    if name not in _REGISTRY:
        known = ", ".join(sorted(_REGISTRY)) or "<none>"
        raise KeyError(f"unknown detector: {name!r} (registered: {known})")
    return _REGISTRY[name]


def names() -> list[str]:
    return sorted(_REGISTRY)


def clear() -> None:
    """Test-only: reset the registry between cases. Do not call from production code."""
    _REGISTRY.clear()
