"""The workspace's catalogue in the shape the Traces client frontend reads (its ``src/data/seed.js``).

Built from the stored products, components, sales lines and partners on every read; nothing
here is stored. Keys starting with ``x_`` are values the client frontend needs that answer no
data point (a component's site, a product's factory, rating inputs, ...).
"""

from __future__ import annotations

import json
from typing import Any

from app.catalog.fields import number, value
from app.catalog.models import Product
from app.catalog.partners import Partner


def _json(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _num(raw: str | None) -> float | int | None:
    n = number(raw)
    if n is None:
        return None
    return int(n) if float(n).is_integer() else n


def component(c: Any) -> dict[str, Any]:
    f = c.fields
    piece = _json(value(f, "x_piece"))
    out: dict[str, Any] = {
        "id": c.code,
        "name": value(f, "component_name"),
        "material": value(f, "material"),
        "spec": value(f, "x_spec"),
        "vendor": value(f, "supplier_id"),
        "site": value(f, "x_site"),
        "ram": value(f, "x_ram"),
        "dk": value(f, "x_dk"),
        "recycled": _num(value(f, "recycled_content_pct")) or 0,
        "level": value(f, "packaging_level"),
        "devexSpec": value(f, "x_devex_spec"),
        "rate": _json(value(f, "x_rate")),
        "weightSource": value(f, "weight_source"),
    }
    if value(f, "x_plastic"):
        out["plastic"] = value(f, "x_plastic")
    if value(f, "x_household") == "No":
        out["household"] = False
    if piece:
        out["piece"] = {**piece, "weight": _num(value(f, "weight_g")), "units": _num(value(f, "units_per_pack")) or 1}
    else:
        out["weight"] = _num(value(f, "weight_g"))
    return out


def sku(p: Product, markets: list[str]) -> dict[str, Any]:
    f = p.fields
    units = dict.fromkeys(markets, 0)
    # A sales line without a market counts for the one market asked about (as the platform's EPR
    # always treated it); with several markets it cannot be placed and is left out.
    only = markets[0] if len(markets) == 1 else None
    for s in p.sales:
        mk = (value(s.fields, "market") or "").upper() or only
        if mk:
            placed = number(value(s.fields, "units_placed")) or 0
            exported = number(value(s.fields, "units_exported")) or 0
            # Exports above units placed cannot be right (rule V58): not used until corrected.
            units[mk] = int(units.get(mk, 0) + placed - (exported if exported <= placed else 0))
    return {
        "id": value(f, "x_ref") or p.sku,
        "code": p.sku,
        "name": value(f, "product_name") or p.sku,
        "brand": value(f, "brand"),
        "format": value(f, "x_format"),
        "plant": value(f, "x_plant"),
        "plants": _json(value(f, "x_plants")) or {},
        "packType": value(f, "x_pack_type"),
        "units": units,
        "prevUnits": _json(value(f, "x_prev_units")) or dict.fromkeys(markets, 0),
        "ram": value(f, "x_ram"),
        "dk": value(f, "x_dk"),
        "ppwrGrade": value(f, "x_ppwr_grade"),
        "gtin": value(f, "gtin"),
        "components": [component(c) for c in p.components],
    }


def vendor(v: Partner) -> dict[str, Any]:
    d = dict(v.details)
    return {
        "id": v.code,
        "name": v.name,
        "cc": v.country,
        "city": v.city,
        "country": d.pop("country_name", ""),
        **d,
    }


def plant(v: Partner) -> dict[str, Any]:
    d = v.details
    return {"id": v.code, "name": v.name, "town": v.city, "country": d.get("country_name", ""), "ll": d.get("ll")}


def catalogue(products: list[Product], partners: list[Partner], markets: list[str]) -> dict[str, Any]:
    # The frontend's own order (its ids A, B, C, ...), then any other product by SKU.
    ordered = sorted(products, key=lambda p: (value(p.fields, "x_ref") or "~", p.sku))
    return {
        "skus": [sku(p, markets) for p in ordered],
        "vendors": [vendor(v) for v in partners if v.kind == "supplier"],
        "plants": [plant(v) for v in partners if v.kind == "plant"],
    }
