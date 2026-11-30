"""Hotspots and fee drill records: port of ``utils/hotspotRule.js`` and ``utils/feeDrill.js``."""

from __future__ import annotations

from typing import Any

# Two-test hotspot rule (utils/hotspotRule.js HOT)
HOT = {"cumShare": 0.75, "intensity": 1.5}
DEFAULT_FX = {"EUR": 1.0, "GBP": 0.86, "DKK": 7.46}


def _to_gbp(amount: float, currency: str, fx: dict[str, float]) -> float:
    if currency == "GBP":
        return amount
    return amount * fx["GBP"] / fx[currency]


def _sku_plant(sku: dict[str, Any], market_code: str) -> str | None:
    plants = sku.get("plants") or {}
    if isinstance(plants, dict):
        return plants.get(market_code) or plants.get("default")
    return None


def _countries_in_scope(fees_out: dict[str, Any]) -> list[str]:
    if fees_out.get("markets"):
        return sorted(m["key"] for m in fees_out["markets"])
    scope = fees_out.get("scope") or {}
    return [k for k in ("dk", "uk") if scope.get(k)]


def country_lines(
    fees_out: dict[str, Any],
    skus_by_id: dict[str, dict[str, Any]],
    market_key: str,
    fx: dict[str, float],
) -> list[dict[str, Any]]:
    """Build per-component lines in GBP for ``market_key`` (``'uk'``, ``'dk'``, or ``'both'``)."""
    if market_key == "both":
        by_id: dict[str, dict[str, Any]] = {}
        for c in _countries_in_scope(fees_out):
            for line in country_lines(fees_out, skus_by_id, c, fx):
                existing = by_id.get(line["id"])
                if existing is None:
                    by_id[line["id"]] = {**line, "c": "both", "rating": None, "rate": None}
                    continue
                if existing["plant"] != line["plant"]:
                    existing["plant"] = None
                existing["units"] += line["units"]
                existing["kg"] += line["kg"]
                existing["fee"] += line["fee"]
                existing["feeNative"] = existing["fee"]
        out: list[dict[str, Any]] = []
        for g in by_id.values():
            kg = g["kg"]
            units = g["units"]
            g["rate"] = g["fee"] / kg if kg else 0.0
            g["perK"] = g["fee"] / (units / 1000.0) if units else 0.0
            g["perKg"] = g["fee"] / kg if kg else 0.0
            out.append(g)
        return out

    mk = market_key.upper()
    lines_out: list[dict[str, Any]] = []
    for line in fees_out.get("lines") or []:
        part = line.get(market_key)
        if not part:
            continue
        units = float(part.get("units") or 0)
        if units <= 0:
            continue
        sku = skus_by_id.get(line["sku"], {})
        kg = float(part.get("tonnes") or 0) * 1000.0 if market_key == "uk" else float(part.get("kg") or 0)
        fee_native = float(part.get("fee") or 0)
        fee_gbp = fee_native if market_key == "uk" else _to_gbp(fee_native, "DKK", fx)
        lines_out.append(
            {
                "id": line["id"],
                "sku": line["sku"],
                "c": market_key,
                "plant": _sku_plant(sku, mk),
                "skuName": sku.get("name", line["sku"]),
                "name": line["name"],
                "material": line["material"],
                "packType": sku.get("format"),
                "weight": line.get("weight") or 0.0,
                "units": units,
                "kg": kg,
                "fee": fee_gbp,
                "feeNative": fee_native,
                "rating": part.get("rating"),
                "rate": part.get("rate"),
                "perK": fee_gbp / (units / 1000.0) if units else 0.0,
                "perKg": fee_gbp / kg if kg else 0.0,
            }
        )
    return lines_out


def packs_of(lines: list[dict[str, Any]]) -> float:
    """Count each SKU once per country, not once per component."""
    seen: dict[str, float] = {}
    for line in lines:
        seen[f"{line['sku']}|{line.get('c') or ''}"] = float(line["units"])
    return sum(seen.values())


def _driver_of(line: dict[str, Any], all_lines: list[dict[str, Any]]) -> dict[str, Any]:
    units_sum = sum(x["units"] for x in all_lines)
    kg_sum = sum(x["kg"] for x in all_lines)
    avg = {
        "Volume": units_sum / (len(all_lines) or 1),
        "Weight": (sum(x["weight"] * x["units"] for x in all_lines) / units_sum) if units_sum else 0.0,
        "Rating": (sum((x["rate"] or 0.0) * x["kg"] for x in all_lines) / kg_sum) if kg_sum else 0.0,
    }
    val = {"Volume": line["units"], "Weight": line["weight"], "Rating": line["rate"] or 0.0}
    factors = [{"k": k, "x": val[k] / (avg[k] or 1.0)} for k in avg]
    factors.sort(key=lambda item: item["x"], reverse=True)
    return factors[0]


def hotspot_rule(
    fees_out: dict[str, Any],
    skus_by_id: dict[str, dict[str, Any]],
    market_key: str,
    fx: dict[str, float],
) -> dict[str, Any]:
    """Run Test A (concentration <= 75% cumulative) and Test B (intensity >= 1.5x avg per 1k)."""
    lines = country_lines(fees_out, skus_by_id, market_key, fx)
    total_fee = sum(x["fee"] for x in lines)
    total_kg = sum(x["kg"] for x in lines)
    packs = packs_of(lines)
    per_k = total_fee / (packs / 1000.0) if packs else 0.0
    per_kg = total_fee / total_kg if total_kg else 0.0

    ranked = sorted(lines, key=lambda x: x["fee"], reverse=True)
    bar = per_k * HOT["intensity"]
    cum = 0.0
    crossed = False
    rows: list[dict[str, Any]] = []
    for line in ranked:
        share = line["fee"] / total_fee if total_fee else 0.0
        before = cum
        cum += share
        in_band = not crossed
        if not crossed and cum >= HOT["cumShare"] - 1e-9:
            crossed = True
        over_bar = line["perK"] >= bar
        cls = "critical" if (in_band and over_bar) else ("volume" if in_band else ("intensity" if over_bar else None))
        rows.append(
            {
                **line,
                "share": share,
                "cumBefore": before,
                "cum": cum,
                "a": in_band,
                "b": over_bar,
                "cls": cls,
                "ratio": line["perK"] / per_k if per_k else 0.0,
                "driver": _driver_of(line, ranked),
            }
        )
    hot = sorted([r for r in rows if r["cls"]], key=lambda x: x["perK"], reverse=True)
    return {
        "k": market_key,
        "fee": total_fee,
        "kg": total_kg,
        "packs": packs,
        "perK": per_k,
        "perKg": per_kg,
        "bar": bar,
        "inBand": sum(1 for r in rows if r["a"]),
        "overBar": sum(1 for r in rows if r["b"]),
        "hotShare": sum(r["share"] for r in hot),
        "rows": rows,
        "hot": hot,
    }


def drill_records(
    fees_out: dict[str, Any],
    skus_by_id: dict[str, dict[str, Any]],
    fx: dict[str, float],
) -> list[dict[str, Any]]:
    """Build ``feeDrill.js`` records: one record per component per market in scope."""
    in_scope = set(_countries_in_scope(fees_out))
    out: list[dict[str, Any]] = []
    for line in fees_out.get("lines") or []:
        sku = skus_by_id.get(line["sku"], {})
        comp = next((c for c in sku.get("components") or [] if c.get("id") == line["id"]), {})
        base = {
            "sku": line["sku"],
            "vendor": comp.get("vendor"),
            "comp": line["id"],
            "material": line["material"],
            "weight": line.get("weight") or 0.0,
            "spec": comp.get("spec"),
        }
        if "uk" in in_scope and line.get("uk"):
            uk = line["uk"]
            out.append(
                {
                    **base,
                    "nh": not line.get("household", True),
                    "plant": _sku_plant(sku, "UK"),
                    "market": "UK",
                    "units": uk["units"],
                    "rating": uk["rating"],
                    "t": uk["tonnes"],
                    "fee": uk["fee"],
                }
            )
        if "dk" in in_scope and line.get("dk"):
            dk = line["dk"]
            out.append(
                {
                    **base,
                    "dkMat": dk.get("material"),
                    "plant": _sku_plant(sku, "DK"),
                    "market": "DK",
                    "units": dk["units"],
                    "rating": dk["rating"],
                    "t": dk["kg"] / 1000.0,
                    "fee": _to_gbp(dk["fee"], "DKK", fx),
                }
            )
    return out


def compute_hotspots(
    fees_out: dict[str, Any],
    skus_list: list[dict[str, Any]],
    fx: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute hotspot rule outputs per market (plus ``both``) and fee-drill records."""
    fx_map = fx if fx is not None else DEFAULT_FX
    skus_by_id = {s["id"]: s for s in skus_list}
    in_scope = _countries_in_scope(fees_out)
    choices = [*in_scope, "both"] if len(in_scope) > 1 else in_scope
    return {
        "rule": HOT,
        "choices": choices,
        "markets": {k: hotspot_rule(fees_out, skus_by_id, k, fx_map) for k in choices},
        "records": drill_records(fees_out, skus_by_id, fx_map),
    }
