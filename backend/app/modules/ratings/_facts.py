"""Helpers shared by the rating schemes: reading a part's facts the way the Traces frontend does."""

from __future__ import annotations

import math
from typing import Any

# Typical density (g/cm³) when a part does not state its own.
DENSE: dict[str, float] = {
    "PET": 1.38,
    "PETG": 1.27,
    "PS": 1.05,
    "PVC": 1.4,
    "PLA": 1.24,
    "silicone": 1.15,
    "PP": 0.9,
    "PE": 0.92,
    "HDPE": 0.95,
    "metallised PP": 0.92,
    "paper": 0.8,
}


def has(v: Any) -> bool:
    return v is not None and v != ""


def facts(part: dict[str, Any]) -> dict[str, Any]:
    return part.get("f") or {}


def dens(f: dict[str, Any]) -> float | None:
    return f["density"] if has(f.get("density")) else DENSE.get(f.get("polymer") or "")


def num(v: Any) -> float:
    """A number or 0, as JavaScript's ``(v || 0)``."""
    return v if isinstance(v, int | float) and not isinstance(v, bool) else 0


def gt(a: float | None, b: float) -> bool:
    """``a > b`` where a missing value is never greater (JavaScript compares undefined as false)."""
    return a is not None and a > b


def ge(a: float | None, b: float) -> bool:
    return a is not None and a >= b


def js_round(x: float) -> int:
    """``Math.round``: halves go up."""
    return math.floor(x + 0.5)


def name(part: dict[str, Any]) -> str:
    return (part.get("name") or "").lower()


def weight(part: dict[str, Any]) -> float:
    return num(part.get("weight"))
