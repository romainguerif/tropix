"""Shared helpers for translators: coercion, sanitization, clamping.

Centralized because the same Clarisse quirks (yes/no IDENTs, epsilon
sentinels, `<empty>` values, editor-position metadata) appear on every
item type and must be neutralized consistently.
"""

from __future__ import annotations

from typing import Any

from ..parser.ast import EMPTY

# Below this magnitude a float is Clarisse's uninitialized-zero sentinel
# (observed: 8.89824524846259e-43, 1.8917529268385e-43). Real shading
# parameters never approach this scale.
EPSILON_SENTINEL_THRESHOLD = 1e-30


def clamp_epsilon(value: float, threshold: float = EPSILON_SENTINEL_THRESHOLD) -> float:
    """Return 0.0 if ``value`` is within Clarisse's uninitialized-sentinel band."""
    return 0.0 if abs(value) < threshold else value


def coerce_yes_no(value: Any) -> bool:
    """Coerce Clarisse's unquoted ``yes``/``no`` IDENT into a Python bool.

    Anything that is already a bool passes through. Real bools are not
    produced by the parser, but downstream code may have re-typed.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value == "yes":
            return True
        if value == "no":
            return False
    raise ValueError(f"expected 'yes' or 'no' IDENT, got {value!r}")


def is_empty(value: Any) -> bool:
    """True if the value is Clarisse's ``<empty>`` sentinel."""
    return value is EMPTY


def sanitize_float(value: Any) -> float:
    """Coerce a scalar to float and clamp the epsilon sentinel."""
    if isinstance(value, bool):
        raise TypeError(f"expected numeric scalar, got bool {value!r}")
    return clamp_epsilon(float(value))


def sanitize_color3(value: Any) -> tuple[float, float, float]:
    """Coerce a ``[r, g, b]`` list to a clamped 3-tuple of floats."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"expected a 3-component list, got {value!r}")
    return (
        clamp_epsilon(float(value[0])),
        clamp_epsilon(float(value[1])),
        clamp_epsilon(float(value[2])),
    )


def sanitize_vec3(value: Any) -> tuple[float, float, float]:
    """Alias for :func:`sanitize_color3` — semantic distinction only."""
    return sanitize_color3(value)
