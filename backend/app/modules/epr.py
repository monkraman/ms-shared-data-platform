"""EPR fee calculation for the platform's Compliance, Home, Insights and SKU screens.

Backed by the regime registry (``app/modules/registry.py``) and the shared fee engine
(``app/modules/fees.py``), so the platform's Compliance screen shows the exact same fee as
``GET /api/v1/client/fees`` for the same workspace.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from app.catalog import client_view
from app.catalog.fields import NOT_MEASURED_SOURCES, number, value
from app.catalog.models import Product
from app.modules import assessment, fees
from app.modules.ratings import prepare

_SEED = Path(__file__).resolve().parent.parent.parent / "seeds" / "regimes" / "regimes.json"

_MATERIAL_CODES = {
    "Aluminium": "AL",
    "Fibre-based composite": "FC",
    "Fibre composite": "FC",
    "Glass": "GL",
    "Paper and card": "PC",
    "Paper/board": "PC",
    "Plastic": "PL",
    "Steel": "ST",
    "Wood": "WD",
    "Other": "OT",
}

_SB54_TARGETS = [
    {"label": "Single-use packaging recyclable or compostable", "target": "100% by 2032"},
    {"label": "Plastic packaging recycled", "target": "65% by 2032"},
    {"label": "Plastic packaging source reduction", "target": "25% by 2032"},
]

_PPWR_DK = {
    "name": "PPWR Denmark",
    "kind": "doc",
    "module": "PPWR",
    "country": "DK",
    "regulation": "Regulation (EU) 2025/40",
}


@cache
def default_registry() -> fees.Registry:
    """Fallback registry from ``seeds/regimes/regimes.json`` when no DB registry is passed."""
    return fees.registry_from_json(json.loads(_SEED.read_text(encoding="utf-8")))


def _find_regime(reg: fees.Registry, regime_id: str) -> fees.Regime:
    norm = regime_id.replace("_", "-")
    for r in reg.regimes:
        if r.id == norm or r.id == regime_id:
            return r
    raise KeyError(regime_id)


def regimes(reg: fees.Registry | None = None) -> dict[str, dict[str, Any]]:
    """Regime metadata keyed by platform id (``epr_uk``, ``epr_dk``, ``sb54_ca``, ``ppwr_dk``)."""
    reg = reg or default_registry()
    out: dict[str, dict[str, Any]] = {}
    for r in reg.regimes:
        rs = r.rate_sets[-1] if r.rate_sets else None
        out[r.id.replace("-", "_")] = {
            "name": r.name,
            "kind": "epr",
            "module": r.module,
            "country": r.country,
            "currency": r.currency,
            "fee_channels": ["Household"] if r.charges == "household" else ["Household", "Non-household"],
            "rates_status": rs.status if rs else "placeholder",
            "rates_note": rs.note if rs else "",
        }
    out["ppwr_dk"] = _PPWR_DK
    return out


def material_code(material: str) -> str | None:
    text = material.strip()
    if not text:
        return None
    for name, code in _MATERIAL_CODES.items():
        if name.lower() == text.lower():
            return code
    return "OT"


def in_scope(regime: dict[str, Any], tenant: Any, *, preview: bool = False) -> bool:
    """Whether the workspace covers the regime: its module is on and its country is in scope."""
    modules = set(tenant.modules) if tenant else set()
    countries = set(tenant.countries) if tenant else set()
    in_country = regime["country"] in countries or (preview and regime["country"] == "US-CA")
    return (not modules or regime["module"] in modules) and (not countries or in_country)


def years(products: list[Product]) -> list[str]:
    return sorted(
        {value(s.fields, "period") for p in products for s in p.sales if value(s.fields, "period")}, reverse=True
    )


def _date_for_year(year: str | None) -> date:
    if year and len(year) >= 4 and year[:4].isdigit():
        y = int(year[:4])
        # Use 30 Nov of that year so e.g. 2026 hits UK 2026-27 (from 2026-04-01) and 2025 hits 2025-26
        return date(y, 11, 30)
    return date.today()


def _fee_overrides(overrides: dict[str, dict[str, str]] | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for cid, ch in (overrides or {}).items():
        o: dict[str, Any] = {}
        if "weight_g" in ch and number(ch["weight_g"]) is not None:
            o["weight"] = number(ch["weight_g"])
        if "weight" in ch:
            o["weight"] = ch["weight"]
        if "material" in ch:
            o["material"] = ch["material"]
        if o:
            out[cid] = o
    return out


def calculate(
    regime_id: str,
    products: list[Product],
    year: str | None,
    overrides: dict[str, dict[str, str]] | None = None,
    *,
    reg: fees.Registry | None = None,
) -> dict[str, Any]:
    """The regime's fees for a year, computed via ``fees.calculate`` on the registry."""
    reg = reg or default_registry()
    regime = _find_regime(reg, regime_id)
    available = years(products)
    year = year or (available[0] if available else None)
    on = _date_for_year(year)
    rate_set = regime.rate_set(on) or (regime.rate_sets[-1] if regime.rate_sets else None)

    filtered = (
        [
            type(
                "_P",
                (),
                {
                    "sku": p.sku,
                    "fields": p.fields,
                    "components": p.components,
                    "sales": [s for s in p.sales if value(s.fields, "period") == year],
                },
            )()
            for p in products
        ]
        if year
        else products
    )

    comp_meta = {c.code: c for p in products for c in p.components}
    skus = prepare(client_view.catalogue(filtered, [], [regime.country])["skus"])
    for s in skus:
        for c in s["components"]:
            if not c.get("rate") and c["id"] in comp_meta:
                c["ram"] = assessment.component(comp_meta[c["id"]].fields, c.get("material") or "")["ram"]
    calc = fees.calculate(skus, reg, [regime.country], on=on, overrides=_fee_overrides(overrides))
    sku_names = {p.sku: (value(p.fields, "product_name") or p.sku) for p in products}
    sku_by_id = {(value(p.fields, "x_ref") or p.sku): p.sku for p in products}

    tonnes: dict[str, float] = defaultdict(float)
    fee_tonnes: dict[str, float] = defaultdict(float)
    mat_fees: dict[str, float] = defaultdict(float)
    mat_names: dict[str, str] = {}
    mat_rates: dict[str, float] = {}
    p_tonnes: dict[str, float] = defaultdict(float)
    p_materials: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_component: list[dict[str, Any]] = []

    for line in calc["lines"]:
        part = line[regime.key]
        mat = line.get("material") or "Other"
        code = material_code(mat) or "OT"
        mat_names[code] = mat
        t = part["tonnes"] if "tonnes" in part else part["kg"] / 1000
        fee = part["fee"]
        charged = regime.charges != "household" or line.get("household") is not False
        tonnes[code] += t
        if charged:
            fee_tonnes[code] += t
            mat_rates[code] = part["rate"]
        mat_fees[code] += fee
        sku_code = sku_by_id.get(line["sku"], line["sku"])
        p_tonnes[sku_code] += t
        p_materials[sku_code][mat] += t

        c_obj = comp_meta.get(line["id"])
        raw_w = number(value(c_obj.fields, "weight_g")) if c_obj else line.get("weight")
        upp = (number(value(c_obj.fields, "units_per_pack")) or 1) if c_obj else 1
        by_component.append(
            {
                "sku": sku_code,
                "product_name": sku_names.get(sku_code, sku_code),
                "component_id": line["id"],
                "name": line.get("name") or "",
                "level": line.get("level") or "",
                "material": mat,
                "material_code": code,
                "weight_g": raw_w or 0.0,
                "per_unit_g": (raw_w / upp) if raw_w else (line.get("weight") or 0.0),
                "fee_units": part["units"] if charged else 0.0,
                "tonnes": t,
                "fee": fee,
                "rate": part["rate"],
                "ram": part.get("rating"),
                "factor": 1.0 + part.get("mod", 0.0),
                "estimated": c_obj is not None and value(c_obj.fields, "weight_source") in NOT_MEASURED_SOURCES,
                "recyclability": value(c_obj.fields, "recyclability_result") if c_obj else "",
                "recycled_content_pct": line.get("recycled"),
            }
        )

    total_fee = calc[regime.key]
    by_material = [
        {
            "code": code,
            "name": mat_names[code],
            "tonnes": round(tonnes[code], 3),
            "fee_tonnes": round(fee_tonnes[code], 3),
            "rate": round(mat_rates.get(code, 0.0), 2),
            "fee": round(mat_fees[code], 2),
            "share_pct": round(mat_fees[code] / total_fee * 100, 1) if total_fee else 0,
        }
        for code in sorted(tonnes, key=lambda m: -mat_fees[m])
    ]
    by_product = [
        {
            "sku": p.sku,
            "name": sku_names[p.sku],
            "tonnes": round(p_tonnes[p.sku], 3),
            "fee": round(calc["bySku"].get(value(p.fields, "x_ref") or p.sku, {}).get(regime.key, 0.0), 2),
            "main_material": max(p_materials[p.sku], key=p_materials[p.sku].get) if p_materials[p.sku] else None,
        }
        for p in products
        if any(value(s.fields, "period") == year for s in p.sales) or not year
    ]

    without_sales = sum(
        1
        for p in products
        if not any(
            (not year or value(s.fields, "period") == year)
            and (not value(s.fields, "market") or value(s.fields, "market").upper() == regime.country)
            for s in p.sales
        )
    )
    estimated = sum(1 for c in by_component if c["estimated"])
    return {
        "regime": regime_id,
        "name": regime.name,
        "currency": regime.currency,
        "year": year,
        "years": available,
        "rates_status": rate_set.status if rate_set else "placeholder",
        "rates_note": rate_set.note if rate_set else "",
        "fee_channels": ["Household"] if regime.charges == "household" else ["Household", "Non-household"],
        "modulated": bool(
            rate_set and (rate_set.modulation or any(len(v) > 1 or "" not in v for v in rate_set.rates.values()))
        ),
        "modulation_note": rate_set.note if rate_set else None,
        "total_fee": round(total_fee, 2),
        "total_tonnes": round(sum(tonnes.values()), 3),
        "fee_tonnes": round(sum(fee_tonnes.values()), 3),
        "products": len(products),
        "by_material": by_material,
        "by_product": sorted(by_product, key=lambda r: -r["fee"]),
        "by_component": sorted(by_component, key=lambda r: -r["fee"]),
        "data_quality": {
            "components": sum(len(p.components) for p in products),
            "missing_weight_or_material": calc["missing_weight"],
            "estimated_weights": estimated,
            "products_without_sales": without_sales,
        },
        "targets": _SB54_TARGETS if regime.id == "sb54-ca" else [],
    }
