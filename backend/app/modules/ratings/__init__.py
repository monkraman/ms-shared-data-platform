"""Recyclability ratings worked out from what a pack is made of, by the published rules.

Each rating scheme is a module (``uk_ram``: UK RAM v1.1 and 2027; ``dk_bilag14``: Denmark Bilag 14). A regime
names the scheme it uses (``regimes.rating_scheme``); a new country with its own scheme adds a module here.
A port of the Traces frontend's ``utils/ratingRules.js`` (``ratePack``) and ``data/seed.js`` (``rateSku``),
checked against it by ``tests/test_fees.py``.

A part: ``{id, name, role: main | integrated | separate, kind: body | cap | label | sleeve | lid, mat:
glass | steel | aluminium | plastic | paper, weight, f: facts}``.
"""

from __future__ import annotations

from typing import Any

from app.modules.ratings import dk_bilag14, uk_ram
from app.modules.ratings._facts import js_round

# Traces' material names → the rules' material classes.
RULE_MAT = {
    "Plastic": "plastic",
    "Glass": "glass",
    "Steel": "steel",
    "Aluminium": "aluminium",
    "Paper and card": "paper",
}
_WORST = {"Green": 0, "Amber": 1, "Yellow": 1, "Red": 2}

SOURCES = {
    "uk": {
        "name": "Recyclability Assessment Methodology (RAM)",
        "v11": "RAM v1.1, Apr 2025 · 2026 data",
        "v27": "RAM 2027, Jul 2026 · 2027 data",
        "url": "https://www.gov.uk/government/publications/assess-packaging-recyclability-recyclability-assessment-methodology-ram-2027",
    },
    "dk": {
        "name": "Bekendtgørelse om udvidet producentansvar for emballage, bilag 14",
        "ref": "BEK nr. 851 af 28/09/2026",
        "url": "https://www.retsinformation.dk/eli/lta/2025/1146",
    },
}


def worst(ratings: list[str]) -> str:
    out = "Green"
    for r in ratings:
        if _WORST.get(r, 0) > _WORST[out]:
            out = r
    return out


def rate_pack(parts: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Rate every part of one pack: ``{part id: {uk, dk, uk27, ukWhy, dkWhy, uk27Why, item, dkMaterial}}``."""
    res: dict[str, dict[str, Any]] = {}
    mains = [p for p in parts if p.get("role") == "main"]
    integ = [p for p in parts if p.get("role") == "integrated"]
    groups: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    if mains:
        groups.append((mains[0], integ))
    groups += [(p, []) for p in parts if p.get("role") == "separate"]
    for m, ints in groups:
        u, u27, d = uk_ram.item(m, ints, 2026), uk_ram.item(m, ints, 2027), dk_bilag14.item(m, ints)
        for p in [m, *ints]:
            res[p["id"]] = {
                "uk": u["r"],
                "dk": d["r"],
                "uk27": u27["r"],
                "ukWhy": u["out"],
                "dkWhy": d["out"],
                "uk27Why": u27["out"],
                "item": m["id"],
                "dkMaterial": m.get("mat"),
            }
    # a part with no role is rated alone, red, as undocumented
    why = [{"rating": "Red", "rule": "Evidence", "why": "How this part sits on the pack is not documented."}]
    for p in parts:
        if p["id"] not in res:
            res[p["id"]] = {
                "uk": "Red",
                "dk": "Red",
                "uk27": "Red",
                "ukWhy": why,
                "dkWhy": why,
                "uk27Why": why,
                "item": p["id"],
                "dkMaterial": p.get("mat"),
            }
    return res


def rate_sku(sku: dict[str, Any], patches: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Rate one SKU (Traces shape), optionally with changes to some components:
    ``{component id: {material?, weight?, recycled?, facts?}}``."""
    patches = patches or {}
    parts = []
    for c in sku["components"]:
        p = patches.get(c["id"]) or {}
        rate = c.get("rate") or {}
        fx = {**(rate.get("f") or {}), **(p.get("facts") or {})}
        if p.get("recycled") is not None:
            fx["pcr"] = p["recycled"]
        parts.append(
            {
                "id": c["id"],
                "name": c.get("name"),
                "role": rate.get("role"),
                "kind": rate.get("kind"),
                "mat": RULE_MAT.get(p.get("material") or c.get("material")),
                "weight": p["weight"] if p.get("weight") is not None else c.get("weight"),
                "f": fx,
            }
        )
    res = rate_pack(parts)
    by_id = {c["id"]: c for c in sku["components"]}
    for c in sku["components"]:
        item = by_id.get(res[c["id"]]["item"])
        res[c["id"]]["dkMaterial"] = item["material"] if item else c.get("material")
    return res


def prepare(skus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the frontend's ``prepare()`` adds: weight per sales unit for shared pieces, then each component's
    ratings and each SKU's worst rating. Changes the SKUs in place and returns them."""
    for s in skus:
        for c in s["components"]:
            if c.get("piece"):
                c["weight"] = (
                    js_round(c["piece"]["weight"] / c["piece"]["units"] * 1000) / 1000
                    if c["piece"].get("weight") is not None
                    else None
                )
    for s in skus:
        res = rate_sku(s)
        for c in s["components"]:
            x = res[c["id"]]
            c["ram"], c["dk"], c["ram2027"], c["dkMaterial"] = x["uk"], x["dk"], x["uk27"], x["dkMaterial"]
            c["ratedBy"] = {"uk": x["ukWhy"], "dk": x["dkWhy"], "uk27": x["uk27Why"], "item": x["item"]}
        household = [c for c in s["components"] if c.get("household") is not False]
        s["ram"] = worst([c["ram"] for c in household])
        s["dk"] = worst([c["dk"] for c in s["components"]])
        s["ram2027"] = worst([c["ram2027"] for c in household])
    return skus
