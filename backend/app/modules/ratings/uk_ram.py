"""UK Recyclability Assessment Methodology (RAM), GOV.UK: v1.1 (Apr 2025) for 2026 data, RAM 2027 (Jul 2026)
for 2027 data. One rating per item of packaging: the main body plus everything that stays on it through
sorting. A port of ``ukItem`` in the Traces frontend's ``utils/ratingRules.js``; keep the two the same.
"""

from __future__ import annotations

from typing import Any

from app.modules.ratings._facts import dens, facts, gt, has, js_round, name, num, weight

ORDER = {"Green": 0, "Amber": 1, "Red": 2}


def item(main: dict[str, Any], integ: list[dict[str, Any]], year: int) -> dict[str, Any]:
    v27 = year >= 2027
    ver = "RAM 2027" if v27 else "RAM v1.1"
    out: list[dict[str, str]] = []
    state = {"r": "Green"}

    def hit(rating: str, rule: str, why: str) -> None:
        if ORDER[rating] > ORDER[state["r"]]:
            state["r"] = rating
        out.append({"rating": rating, "rule": f"{ver} · {rule}", "why": why})

    def done() -> dict[str, Any]:
        return {"r": state["r"], "out": out, "ver": ver}

    f = facts(main)
    labels = [p for p in integ if p.get("kind") in ("label", "sleeve")]
    caps = [p for p in integ if p.get("kind") == "cap"]
    parts = [main, *integ]

    def missing(key: str, what: str) -> bool:
        if not has(f.get(key)):
            hit("Red", "Evidence", f"{what} is not documented, so the item cannot be shown to meet Green or Amber.")
            return True
        return False

    mat = main.get("mat")
    if mat == "glass":
        if missing("glass", "The glass type"):
            return done()
        if f["glass"] != "soda-lime":
            hit("Red", "Glass · collection", "Only soda-lime glass is collected for recycling; this glass type is not.")
        colours = ["clear", "flint", "green", "blue", "amber", "brown"]
        if not v27 and has(f.get("colour")) and f["colour"] not in colours:
            hit(
                "Amber",
                "Glass · application",
                f"Glass coloured {f['colour']} has a smaller market than clear, green, blue or amber glass.",
            )
        if not out:
            closures = " and closures under 40 mm" if caps else ""
            out.append(
                {
                    "rating": "Green",
                    "rule": f"{ver} · Glass",
                    "why": f"Soda-lime glass is collected and recycled at scale. Attached labels{closures} are rated "
                    "with the jar.",
                }
            )
        return done()

    if mat in ("steel", "aluminium"):
        metal = "steel" if mat == "steel" else "aluminium"
        total = sum(weight(p) for p in parts) or 1
        other = sum(weight(p) for p in integ if p.get("mat") != mat) / total * 100
        if num(f.get("maxDimMm")) > 300:
            hit(
                "Amber" if v27 else "Red",
                f"{metal} · sortation",
                f"Over 300 mm in one dimension, so it is not sorted with {metal} packaging.",
            )
        if other > 30:
            hit(
                "Amber",
                f"{metal} · application",
                f"{js_round(other)}% of the item is not {metal}, above the 30% limit.",
            )
        if not out:
            share = "nothing else" if other < 1 else f"only {other:.1f}% of the item is"
            out.append(
                {
                    "rating": "Green",
                    "rule": f"{ver} · {metal.capitalize()}",
                    "why": f"{metal.capitalize()} is collected and recycled at scale; {share} another material, "
                    "well under 30%.",
                }
            )
        return done()

    if mat == "paper":
        out.append(
            {
                "rating": "Green",
                "rule": f"{ver} · Paper or board",
                "why": "Paper and board are collected and recycled at scale.",
            }
        )
        return done()
    if mat != "plastic":
        hit("Red", "Other materials", "Materials outside the RAM categories are rated red.")
        return done()

    # plastic
    if f.get("form") == "flexible":
        hit(
            "Red",
            "Plastic (flexibles)",
            "Flexible plastic is rated red unless a take-back scheme meets the evidence requirements.",
        )
        return done()
    if missing("polymer", "The main polymer"):
        return done()
    polymer = f["polymer"]
    if polymer in ("PVC", "PS"):
        hit("Red", "Plastic (rigids) · reprocessing", f"{polymer} rigid packaging is not recycled in the UK.")
    if f.get("colour") == "carbon black":
        hit("Red", "Plastic (rigids) · sortation", "Carbon black cannot be detected by the near-infrared sorters.")
    evoh = num(f.get("evoh"))

    if polymer == "PET":
        if (evoh > 0) if v27 else (evoh > 10):
            hit(
                "Red",
                "PET bottles · reprocessing",
                "Any EVOH in a PET bottle makes it red." if v27 else f"EVOH at {evoh}% is above the 10% limit for PET.",
            )
        for c in caps:
            cf = facts(c)
            if cf.get("polymer") == "silicone" or cf.get("valve") == "silicone":
                hit(
                    "Red",
                    "PET bottles · reprocessing",
                    f"The {name(c)} contains silicone, which contaminates recycled PET.",
                )
            elif c.get("mat") in ("steel", "aluminium"):
                hit(
                    "Red",
                    "PET bottles · reprocessing",
                    f"A {c['mat']} cap does not separate from PET in the float-sink step.",
                )
            elif v27 and cf.get("polymer") != "PET" and gt(dens(cf), 1):
                hit("Red", "PET bottles · reprocessing", f"The {name(c)} is a non-PET polymer that sinks with the PET.")
        for lbl in labels:
            lf = facts(lbl)
            kind = lbl.get("kind")
            lp = lf.get("polymer")
            if lp in ("PVC", "PS") or lf.get("metallised"):
                hit(
                    "Red",
                    "PET bottles · reprocessing",
                    f"A {'metallised' if lf.get('metallised') else lp} {kind} contaminates recycled PET.",
                )
            elif v27 and lp != "PET" and lp != "paper" and gt(dens(lf), 1):
                hit("Red", "PET bottles · reprocessing", f"The {kind} is a non-PET polymer that sinks with the PET.")
            elif v27 and lp != "PET" and num(lf.get("cover")) > 60 and lp != "paper":
                hit(
                    "Amber",
                    "Plastic (rigids) · sortation",
                    f"The {lp} {kind} covers {lf.get('cover')}% of the bottle, more than 60%, so sorters may read "
                    f"the {kind}, not the bottle.",
                )
        if f.get("colour") == "dark":
            hit(
                "Red" if v27 else "Amber",
                "PET bottles · application",
                "Only clear or light blue PET bottles are rated green or amber."
                if v27
                else "Dark PET has a smaller recycled market than clear.",
            )
    else:
        # HDPE / PP / PE rigids
        p = polymer
        if evoh > 5:
            hit(
                "Red" if v27 else "Amber",
                f"{p} rigids · {'reprocessing' if v27 else 'application'}",
                f"EVOH is {evoh}% of the weight, above the 5% limit.",
            )
        if f.get("barrier") == "PVDC":
            hit("Red", f"{p} rigids · reprocessing", "A PVDC barrier contaminates recycled polyolefin.")
        if f.get("barrier") == "PA":
            hit("Amber", f"{p} rigids · application", "A PA barrier lowers the quality of the recycled polymer.")
        d = dens(f)
        if d is not None and d >= 1:
            hit(
                "Red",
                f"{p} rigids · reprocessing",
                "Additives take the density to 1 g/cm³ or more, so it sinks in the float-sink step.",
            )
        for c in caps:
            cf = facts(c)
            if c.get("mat") in ("steel", "aluminium") or cf.get("polymer") in ("PS", "PVC"):
                what = cf.get("polymer") if c.get("mat") == "plastic" else c.get("mat")
                hit("Red", f"{p} rigids · reprocessing", f"A {what} cap contaminates recycled {p}.")
            valve = cf.get("valve") or ("silicone" if cf.get("polymer") == "silicone" else None)
            if valve == "silicone" and (v27 or p == "HDPE"):
                hit(
                    "Red",
                    f"{p} rigids · reprocessing",
                    f"The {name(c)} has a silicone valve, which does not separate and contaminates recycled {p}.",
                )
        for lbl in labels:
            lf = facts(lbl)
            kind = lbl.get("kind")
            lp = lf.get("polymer")
            metallised = lf.get("metallised")
            if lp == "PVC" or (metallised and (v27 or p == "HDPE" or lp == "metallised PET")):
                hit(
                    "Red",
                    f"{p} rigids · reprocessing",
                    f"A {'metallised' if metallised else 'PVC'} {kind} contaminates recycled {p}.",
                )
            elif v27 and lp != p and lp != "paper" and num(lf.get("cover")) > 60:
                hit(
                    "Amber",
                    "Plastic (rigids) · sortation",
                    f"The {lp} {kind} covers {lf.get('cover')}% of the pack, more than 60%.",
                )
        if not v27 and f.get("colour") == "dark":
            hit("Amber", f"{p} rigids · application", "Opaque coloured polyolefin has a smaller recycled market.")
    if not out:
        out.append(
            {
                "rating": "Green",
                "rule": f"{ver} · Plastic (rigids)",
                "why": f"{polymer} is collected and recycled at scale, and nothing on the item stops it being sorted "
                "or reprocessed.",
            }
        )
    return done()
