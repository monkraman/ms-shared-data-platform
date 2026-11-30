"""Proposed values for estimable gaps, with the basis a person can check.

* ``similar_average``: the average of the same field on the workspace's other components of
  the same material and packaging level (then the same material), using recorded values
  (not other estimates); no similar component → no estimate (the gap then needs data).
* ``fixed``: the rule's value (for example 0% recycled content, the conservative choice).
"""

from __future__ import annotations

import re
from typing import Any

from app.catalog.fields import ESTIMATE_SOURCES, fmt, number, value
from app.catalog.models import Component, Product


def _measured(c: Any, field: str) -> float | None:
    if field == "weight_g" and value(c.fields, "weight_source") in ESTIMATE_SOURCES:
        return None
    return number(value(c.fields, field))


def _volume(p: Any) -> float | None:
    text = value(p.fields, "x_format") or value(p.fields, "product_name")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ml|g|l|kg)\b", text, re.IGNORECASE)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(0).lower()
    if unit.endswith("kg") or (unit.endswith("l") and not unit.endswith("ml")):
        n *= 1000
    return n


def _num_val(raw: str) -> int | float:
    n = float(raw)
    return int(n) if n.is_integer() else n


def _sibling_component(
    rule: dict[str, Any], field: str, component: Any, product: Any, products: list[Any]
) -> tuple[Any, str] | None:
    if component is None:
        return None
    if rule.get("when_field") and value(component.fields, rule["when_field"]) != rule.get("when_value"):
        return None
    keys = rule.get("match", ["component_name", "supplier_id"])
    target_vals = [value(component.fields, k) for k in keys]
    if any(not v for v in target_vals):
        return None
    mat = value(component.fields, "material")
    my_vol = _volume(product) if product is not None else None
    candidates: list[tuple[float, Any, Any]] = []
    for p in products:
        for c in p.components:
            if c is component:
                continue
            if [value(c.fields, k) for k in keys] != target_vals:
                continue
            if rule.get("same_material") and mat and value(c.fields, "material") != mat:
                continue
            val = _measured(c, field) if field == "weight_g" else value(c.fields, field)
            if val is None or val == "":
                continue
            p_vol = _volume(p)
            dist = abs(p_vol - my_vol) if (my_vol is not None and p_vol is not None) else 1e9
            candidates.append((dist, p, val))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    _, sib_p, val = candidates[0]
    out_val = _num_val(str(val)) if field == "weight_g" else val
    return out_val, f"Same {target_vals[0]} from {target_vals[-1]} on {sib_p.sku}"


def _similar_avg(rule: dict[str, Any], field: str, component: Any, products: list[Any]) -> tuple[Any, str] | None:
    if component is None:
        return None
    material = value(component.fields, "material")
    level = value(component.fields, "packaging_level")
    if not material:
        return None
    others = [c for p in products for c in p.components if c is not component]
    scopes = [
        (
            [
                c
                for c in others
                if value(c.fields, "material") == material and value(c.fields, "packaging_level") == level
            ],
            f"{material} {level.lower()}",
        )
    ]
    if not rule.get("require_level"):
        scopes.append(([c for c in others if value(c.fields, "material") == material], material))
    for scope, label in scopes:
        values = [v for c in scope if (v := _measured(c, field)) is not None]
        if values:
            avg = sum(values) / len(values)
            noun = "component" if len(values) == 1 else "components"
            out_val = int(avg) if float(avg).is_integer() else round(avg, 2)
            return out_val, f"Average of {len(values)} {label} {noun}"
    return None


def _pack_count_from_name(rule: dict[str, Any], component: Any) -> tuple[int, str] | None:
    if component is None:
        return None
    name = value(component.fields, "component_name")
    nouns = "|".join(re.escape(n) for n in rule.get("nouns", []))
    m = re.search(rf"\b(\d+)\s*(?:-|\s)?(?:{nouns})s?\b", name, re.IGNORECASE)
    if not m:
        return None
    n = int(m.group(1))
    return (n, f"Pack count from component name ({name})") if n >= 1 else None


def _primary_equals_one(component: Any) -> tuple[int, str] | None:
    if component is not None and value(component.fields, "packaging_level") == "Primary":
        return 1, "Primary packaging wraps 1 sales unit"
    return None


def _material_from_kind(rule: dict[str, Any], component: Any) -> tuple[str, str] | None:
    if component is None:
        return None
    name = value(component.fields, "component_name").lower()
    for mat, keywords in (rule.get("map") or {}).items():
        if any(kw in name for kw in keywords):
            return mat, f"Material inferred from component kind ({value(component.fields, 'component_name')})"
    return None


def _provisional_rating(rule: dict[str, Any], component: Any) -> tuple[str, str] | None:
    if component is None:
        return None
    mat = value(component.fields, "material")
    if not mat:
        return None
    if mat in rule.get("green_materials", []):
        return "Green", f"Provisional rating from material ({mat})"
    if mat != "Plastic":
        return "Red", f"Provisional rating from material ({mat})"
    poly = value(component.fields, "polymer")
    plastic_form = value(component.fields, "x_plastic").lower()
    spec = value(component.fields, "x_spec").lower()
    is_film = "film" in plastic_form or "flexible" in plastic_form or "film" in spec or "sleeve" in spec
    if not is_film and poly in rule.get("green_rigid_polymers", []):
        return "Green", f"Provisional rating for rigid {poly}"
    if is_film and poly in rule.get("amber_film_polymers", []):
        return "Amber", f"Provisional rating for {poly} film/sleeve"
    return "Red", f"Provisional rating for plastic ({poly or 'unspecified'})"


def estimate_gap(
    rules_for_field: list[dict[str, Any]],
    field: str,
    record_kind: str,
    record: Any,
    product: Any,
    products: list[Any],
) -> dict[str, Any] | None:
    """Try each estimation rule for ``field`` in order; return ``{est: {value, rule}, basis}`` or ``None``."""
    comp = record if record_kind == "component" else None
    for rule in rules_for_field:
        method = rule.get("method")
        res: tuple[Any, str] | None = None
        if method == "fixed":
            res = (rule["value"], rule.get("basis", "Default value"))
        elif method == "sibling_component":
            res = _sibling_component(rule, field, comp, product, products)
        elif method == "similar_average":
            res = _similar_avg(rule, field, comp, products)
        elif method == "pack_count_from_name":
            res = _pack_count_from_name(rule, comp)
        elif method == "primary_equals_one":
            res = _primary_equals_one(comp)
        elif method == "material_from_kind":
            res = _material_from_kind(rule, comp)
        elif method == "provisional_rating":
            res = _provisional_rating(rule, comp)
        if res is not None:
            val, basis = res
            return {"est": {"value": val, "rule": rule["id"]}, "basis": basis}
    return None


def propose(
    estimate: dict[str, Any] | None, field: str, component: Component | None, products: list[Product]
) -> dict[str, str] | None:
    if not estimate:
        return None
    method = estimate.get("method")
    if method == "fixed":
        return {"value": str(estimate.get("value", "")), "method": "fixed", "basis": "Default value"}
    if method != "similar_average" or component is None:
        return None

    material = value(component.fields, "material")
    level = value(component.fields, "packaging_level")
    others = [c for p in products for c in p.components if c is not component]
    for scope, label in (
        ([c for c in others if value(c.fields, "material") == material and value(c.fields, "packaging_level") == level],
         f"{material} {level.lower()}"),
        ([c for c in others if value(c.fields, "material") == material], material),
    ):  # fmt: skip
        values = [v for c in scope if (v := _measured(c, field)) is not None]
        if values and material:
            avg = sum(values) / len(values)
            noun = "component" if len(values) == 1 else "components"
            return {
                "value": fmt(avg),
                "method": "similar_average",
                "basis": f"Average of {len(values)} {label} {noun}",
            }
    return None
