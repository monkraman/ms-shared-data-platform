"""Reference data shipped with the app, generated from the team's data set.

``reference/*.json`` is written by ``node scripts/make-mock-fixtures.js`` in ``frontend/``
from ``reference-docs-teams/datapoints-epr-ppwr-main/src``:

* ``data-points.json``: the regulatory data points (seeded into ``data_points`` by migration 0005),
  the source systems and the outputs they feed.
* ``fields.json``: every collected field, its label, data point and level (product, component...).
* ``sample-products.json``: the sample client's products, used by the simulated ERP/PLM sync.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from app.catalog import catalogue

_DIR = Path(__file__).resolve().parent / "reference"


def _load(name: str) -> Any:
    return json.loads((_DIR / name).read_text(encoding="utf-8"))


@cache
def dictionary() -> dict[str, Any]:
    return _load("data-points.json")


def fields() -> dict[str, dict[str, Any]]:
    """Field key → {label, dp, level, type, allowed}."""
    cached = catalogue.cached_fields()
    return cached if cached is not None else _load("fields.json")


def data_point(code: str) -> dict[str, Any] | None:
    """Return one data point dict by code, preferring the DB cache when loaded."""
    cached = catalogue.cached_points()
    if cached is not None:
        return cached.get(code)
    return next((d for d in dictionary()["data_points"] if d["code"] == code), None)


@cache
def sample_products() -> dict[str, Any]:
    return _load("sample-products.json")


def field_level(key: str) -> str | None:
    info = fields().get(key)
    return info["level"] if info else None


def field_dp(key: str) -> str | None:
    info = fields().get(key)
    return info["dp"] if info else None
