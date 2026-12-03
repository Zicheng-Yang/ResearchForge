"""Unit handling on top of Pint."""
from __future__ import annotations

import numpy as np
import pint

ureg = pint.UnitRegistry()
Quantity = ureg.Quantity


class UnitError(ValueError):
    """Raised when a unit string cannot be parsed."""


def parse_unit(text: str):
    """Parse a unit string. Empty string and '1' mean dimensionless. A value that is not text is a UnitError."""
    if not isinstance(text, str):
        raise UnitError("unit must be text")
    text = (text or "").strip()
    if text in ("", "1", "-", "dimensionless"):
        return ureg.dimensionless
    if len(text) > 80:
        raise UnitError("unit string too long")
    try:
        return ureg.parse_units(text)
    except Exception as exc:  # pint raises several error types
        raise UnitError(f"cannot parse unit '{text}': {exc}") from exc


def quantity(value, unit: str):
    """Build a Pint quantity from a value (scalar or array) and a unit string."""
    return Quantity(np.asarray(value, dtype=float) if not np.isscalar(value) else float(value), parse_unit(unit))


def compatible(unit_a: str, unit_b: str) -> bool:
    """True when two unit strings have the same dimensionality."""
    return parse_unit(unit_a).dimensionality == parse_unit(unit_b).dimensionality


def dimensionality_str(unit: str) -> str:
    return str(parse_unit(unit).dimensionality)


def convert(value, from_unit: str, to_unit: str):
    """Convert a scalar or array between compatible units. Raises on a dimension mismatch."""
    q = quantity(value, from_unit)
    try:
        return q.to(parse_unit(to_unit)).magnitude
    except pint.DimensionalityError as exc:
        raise UnitError(f"cannot convert '{from_unit}' to '{to_unit}': {exc}") from exc
