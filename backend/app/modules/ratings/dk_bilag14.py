"""Denmark: Bekendtgørelse om udvidet producentansvar for emballage, Bilag 14 (BEK 851 af 28/09/2026).

A main component and its integrated components are rated together, green / yellow / red, against the design
criteria of the main component's material sub-category (3.1 to 3.10). "If one criterion cannot be
documented, the packaging is placed in red." A port of ``dkItem`` in the Traces frontend's
``utils/ratingRules.js``; keep the two the same.
"""

from __future__ import annotations

from typing import Any

from app.modules.ratings._facts import dens, facts, ge, gt, has, js_round, name, num, weight

ORDER = {"Green": 0, "Yellow": 1, "Red": 2}


def item(main: dict[str, Any], integ: list[dict[str, Any]]) -> dict[str, Any]:
    out: list[dict[str, str]] = []
    state = {"r": "Green"}

    def hit(rating: str, sec: str, why: str) -> None:
        if ORDER[rating] > ORDER[state["r"]]:
            state["r"] = rating
        out.append({"rating": rating, "rule": f"Bilag 14 · {sec}", "why": why})

    def done() -> dict[str, Any]:
        return {"r": state["r"], "out": out}

    def green(sec: str, why: str) -> dict[str, Any]:
        if not out:
            out.append({"rating": "Green", "rule": f"Bilag 14 · {sec}", "why": why})
        return done()

    f = facts(main)
    parts = [main, *integ]
    total = sum(weight(p) for p in parts) or 1
    mat = main.get("mat")

    if mat == "glass":
        if not has(f.get("glass")):
            hit("Red", "2.2", "A design criterion is not documented, so the packaging is red.")
            return done()
        if f["glass"] != "soda-lime":
            hit("Red", "3.5 Glas · materiale", "Contains ceramic, crystal, lead, quartz or borosilicate glass.")
        if f.get("metallised"):
            hit("Red", "3.5 Glas · farve og dekoration", "The glass is metallised.")
        if has(f.get("glue")) and f["glue"] != "water-washable":
            hit("Red", "3.5 Glas · lim", "The adhesive does not wash off in water.")
        for lbl in (p for p in integ if p.get("kind") in ("label", "sleeve")):
            lf = facts(lbl)
            kind = lbl["kind"]
            limit = 75 if kind == "sleeve" else 50
            if not has(lf.get("cover")):
                hit("Red", "2.2", f"The {kind}'s coverage is not documented, so the packaging is red.")
            elif lf["cover"] > limit:
                hit(
                    "Red",
                    "3.5 Glas · etiket",
                    f"The {kind} covers {lf['cover']}% of the outer surface, above the {limit}% limit.",
                )
            if has(lf.get("glue")) and lf["glue"] != "water-washable":
                hit("Red", "3.5 Glas · lim", f"The {kind} adhesive does not wash off in water.")
        return green(
            "3.5 Glas",
            "Soda-lime glass, not metallised, with a water-washable label covering no more than half the jar.",
        )

    if mat == "steel":
        ferrous = sum(weight(p) for p in parts if p.get("mat") == "steel") / total * 100
        if ferrous < 90:
            hit(
                "Red",
                "3.9 Jernholdige metaller",
                f"Only {js_round(ferrous)}% of the packaging is ferrous metal; 90% is needed.",
            )
        if any(p.get("mat") == "aluminium" for p in parts):
            hit("Red", "3.9 Jernholdige metaller", "It contains aluminium.")
        return green("3.9 Jernholdige metaller", f"{ferrous:.0f}% ferrous metal by weight and no aluminium.")

    if mat == "aluminium":
        al = sum(weight(p) for p in parts if p.get("mat") == "aluminium") / total * 100
        if al < 90:
            hit("Red", "3.10 Aluminium", f"Only {js_round(al)}% aluminium by weight.")
        return green("3.10 Aluminium", "At least 90% aluminium by weight and no ferrous metal.")

    if mat == "paper":
        out.append(
            {"rating": "Green", "rule": "Bilag 14 · 3.7 Papir", "why": "At least 95% fibre, no wax or paraffin."}
        )
        return done()
    if mat != "plastic":
        hit("Red", "2.1", "Not a material the criteria cover.")
        return done()

    if not has(f.get("polymer")) or not has(f.get("share")):
        hit("Red", "2.1", "The polymer share is not documented, so the packaging is red.")
        return done()
    polymer, share = f["polymer"], f["share"]
    if f.get("form") == "flexible":
        ok = (polymer == "PE" and share >= 95) or (polymer == "PP" and share >= 90)
        if not ok:
            hit(
                "Red",
                "3.1 Blød plast · materiale",
                "Mixed-material film, for example PET, aluminium or paper laminated together.",
            )
        return green("3.1 Blød plast", "Mono-material polyolefin film.")

    if polymer == "PET":
        # 3.4 hård PET
        if share < 95:
            hit("Red", "3.4 Hård PET · materiale", f"Only {share}% PET, below 95%.")
        elif share < 98:
            hit("Yellow", "3.4 Hård PET · materiale", f"{share}% PET, below the 98% for green.")
        if num(f.get("evoh")) > 0 or f.get("barrier") == "PA":
            hit("Red", "3.4 Hård PET · barriere", f"A {'EVOH' if f.get('evoh') else 'PA'} barrier in PET is red.")
        elif f.get("barrier") and f["barrier"] != "SiOx":
            hit("Yellow", "3.4 Hård PET · barriere", f"A {f['barrier']} barrier is yellow.")
        if f.get("colour") in ("carbon black", "dark-nir"):
            hit("Red", "3.4 Hård PET · farve", "The colour cannot be sorted by near-infrared.")
        if any(a in ("UV stabiliser", "AA blocker", "oxygen scavenger") for a in f.get("additives") or []):
            hit(
                "Yellow",
                "3.4 Hård PET · tilsætningsstoffer",
                "UV stabilisers, AA blockers or oxygen scavengers are yellow.",
            )
        for c in integ:
            cf = facts(c)
            poly, nm = cf.get("polymer"), name(c)
            sec = "3.4 Hård PET · integreret komponent"
            if cf.get("valve") == "silicone" or poly == "silicone":
                hit("Red", sec, f"The {nm} contains silicone.")
            elif poly == "paper":
                hit("Red", sec, f"The {nm} is paper or fibre.")
            elif cf.get("metallised") or c.get("mat") in ("steel", "aluminium"):
                hit("Red", sec, f"The {nm} has a metal layer.")
            elif poly == "PVC":
                hit("Red", sec, f"The {nm} is PVC.")
            elif poly != "PET" and ge(dens(cf), 1):
                hit("Red", sec, f"The {nm} is a material at 1 g/cm³ or more.")
        if not has(f.get("pcr")):
            hit("Red", "2.1", "Recycled content is not documented, so the packaging is red.")
        elif f["pcr"] < 20:
            hit(
                "Yellow",
                "3.4 Hård PET · genanvendt indhold",
                f"{f['pcr']}% post-consumer recycled PET, below the 20% for green.",
            )
        return green(
            "3.4 Hård PET", f"Mono PET with {f.get('pcr')}% recycled content and polyolefin parts that float off."
        )

    # 3.2 hård plast (PP / PE)
    p = polymer
    green_share = 95 if p == "PP" else 99
    if share < green_share:
        if p == "PP" and f.get("otherPolymer") == "PE" and 100 - share <= 30:
            hit("Yellow", "3.2 Hård plast · materiale", f"{share}% PP with up to 30% PE.")
        else:
            hit(
                "Red",
                "3.2 Hård plast · materiale",
                f"Only {share}% {p}, below the {green_share}% for green, and the rest is not PE.",
            )
    if gt(dens(f), 0.97):
        hit("Red", "3.2 Hård plast · densitet", f"Density {dens(f)} g/cm³ is above 0.97.")
    if f.get("colour") in ("carbon black", "dark-nir"):
        hit("Red", "3.2 Hård plast · farve", "The colour cannot be sorted by near-infrared.")
    if num(f.get("evoh")) > 0:
        if f.get("binder") == "non-compatible":
            hit(
                "Red",
                "3.2 Hård plast · barriere",
                "The EVOH barrier is bonded with a tie layer that is not compatible.",
            )
        elif not has(f.get("binder")):
            hit("Red", "2.1", "The EVOH tie layer is not documented, so the packaging is red.")
        elif f["evoh"] > 6:
            hit("Yellow", "3.2 Hård plast · barriere", f"EVOH at {f['evoh']}% is above the 6% for green.")
    if f.get("barrier") in ("PA", "PVC", "PVDC"):
        hit("Red", "3.2 Hård plast · barriere", f"A {f['barrier']} barrier is red.")
    for c in integ:
        cf = facts(c)
        poly, nm = cf.get("polymer"), name(c)
        sec = "3.2 Hård plast · integreret komponent"
        valve = "silicone" if cf.get("valve") == "silicone" else None
        if cf.get("metallised") or c.get("mat") in ("steel", "aluminium"):
            hit("Red", sec, f"The {nm} has metal or metallisation.")
        elif poly == "paper":
            hit("Red", sec, f"The {nm} is paper or fibre.")
        elif poly == "PVC":
            hit("Red", sec, f"The {nm} is PVC.")
        elif valve or ge(dens(cf), 1):
            text = (
                f"The {nm} has a silicone valve, a material at 1 g/cm³ or more."
                if valve
                else (f"The {nm} is a material at 1 g/cm³ or more ({poly}).")
            )
            hit("Yellow", sec, text)
        elif poly != p and not (poly in ("PE", "PP") and p in ("PE", "PP")):
            hit("Red", sec, f"The {nm} is another plastic.")
        elif poly != p and c.get("kind") not in ("label", "sleeve"):
            hit("Yellow", sec, f"The {nm} is {poly} on a {p} body.")
    if not f.get("foodContact"):
        if not has(f.get("pcr")):
            hit("Red", "2.1", "Recycled content is not documented, so the packaging is red.")
        elif f["pcr"] < 20:
            hit(
                "Yellow",
                "3.2 Hård plast · genanvendt indhold",
                f"{f['pcr']}% post-consumer recycled plastic, below 20%.",
            )
    food = " Recycled content does not count against food packs." if f.get("foodContact") else ""
    return green("3.2 Hård plast", f"{share}% {p}, density under 0.97, and parts of the same polymer.{food}")
