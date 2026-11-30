"""One fee engine for every EPR regime, driven by the regime registry (tables ``regimes``, ``regime_rate_sets``,
``fx_rates``; seeded from ``seeds/regimes/regimes.json``).

A regime names its **kind** (how the fee is worked out) and its **rating** (which recyclability rating
modulates it); its rate sets carry the rates and the dates they apply. A new country of an existing kind is
data only. A new kind adds one calculator to ``CALCULATORS``.

``calculate()`` returns what the Traces frontend's ``calc()`` (``utils/calc.js``) returns: one line per
component with a part per market (``uk``, ``dk``, ...), the total per market in its currency, ``bySku`` and
``totalGBP``. ``tests/test_fees.py`` checks it gives the same numbers as the frontend.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.modules.ratings import rate_sku

# Which field of a rated component holds the rating a regime uses (see ``ratings.prepare``).
RATING_FIELD = {"uk": "ram", "uk27": "ram2027", "dk": "dk"}


@dataclass(frozen=True)
class RateSet:
    valid_from: date
    valid_to: date | None
    status: str  # published | illustrative | indicative | placeholder
    note: str
    rates: dict[str, dict[str, float]]  # material → rating ("" when not rated) → rate per unit
    modulation: dict[str, float] | None = None  # rating → share added to the rate (weight_rate_modulated)
    rating: str | None = None  # overrides the regime's rating for this period (e.g. RAM 2027)

    def applies(self, on: date) -> bool:
        return self.valid_from <= on and (self.valid_to is None or on < self.valid_to)

    def rate(self, material: str, rating: str | None = None) -> float:
        by_rating = self.rates.get(material) or self.rates.get("Other") or {}
        if rating is not None and rating in by_rating:
            return by_rating[rating]
        return by_rating.get("", 0.0)


@dataclass(frozen=True)
class Regime:
    id: str
    name: str
    country: str
    module: str
    currency: str
    kind: str
    unit: str  # tonne | kg
    rating: str  # key in RATING_FIELD
    charges: str  # household | all
    source: str
    rate_sets: list[RateSet] = field(default_factory=list)

    @property
    def key(self) -> str:
        """The market's key in the result (``uk``, ``dk``), as the frontend names it."""
        return self.country.lower()

    def rate_set(self, on: date) -> RateSet | None:
        return next((r for r in self.rate_sets if r.applies(on)), None)


@dataclass(frozen=True)
class Registry:
    regimes: list[Regime]
    fx: dict[str, float]  # currency → units per 1 EUR
    fx_date: date | None = None

    def convert(self, v: float, frm: str, to: str) -> float:
        return v if frm == to else (v / self.fx[frm]) * self.fx[to]

    def for_markets(self, markets: list[str], module: str = "EPR") -> list[Regime]:
        wanted = {m.upper() for m in markets}
        return [r for r in self.regimes if r.module == module and r.country.upper() in wanted]


def _day(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


def registry_from_json(data: dict[str, Any]) -> Registry:
    """The registry from the seed file's shape (also what the tables are loaded from)."""
    regimes = [
        Regime(
            id=r["id"],
            name=r["name"],
            country=r["country"],
            module=r["module"],
            currency=r["currency"],
            kind=r["kind"],
            unit=r["unit"],
            rating=r["rating"],
            charges=r["charges"],
            source=r.get("source", ""),
            rate_sets=[
                RateSet(
                    valid_from=_day(s["valid_from"]),  # type: ignore[arg-type]
                    valid_to=_day(s.get("valid_to")),
                    status=s["status"],
                    note=s.get("note", ""),
                    rates=s["rates"],
                    modulation=s.get("modulation"),
                    rating=s.get("rating"),
                )
                for s in r["rate_sets"]
            ],
        )
        for r in data["regimes"]
    ]
    return Registry(regimes=regimes, fx=data["fx"]["per_eur"], fx_date=_day(data["fx"].get("date")))


# ── Calculators, one per kind ───────────────────────────────────────────────
Part = dict[str, Any]
Calculator = Callable[[Regime, RateSet, dict[str, Any], float, float], Part]


def _rating(regime: Regime, rates: RateSet, c: dict[str, Any]) -> str | None:
    return c.get(RATING_FIELD[rates.rating or regime.rating])


def weight_rate_by_rating(regime: Regime, rates: RateSet, c: dict[str, Any], units: float, uplift: float) -> Part:
    """Tonnes × rate per tonne for the material and rating (UK). Only household packaging is charged when the
    regime charges household; the rest is reported, not charged."""
    rating = _rating(regime, rates, c)
    per = 1e6 if regime.unit == "tonne" else 1e3
    tonnes = (units * c["weight"]) / per
    charged = regime.charges != "household" or c.get("household") is not False
    rate = rates.rate(c["material"], rating) * (1 + uplift / 100) if charged else 0
    return {"units": units, "tonnes": tonnes, "rating": rating, "rate": rate, "fee": tonnes * rate}


def weight_rate_modulated(regime: Regime, rates: RateSet, c: dict[str, Any], units: float, uplift: float) -> Part:
    """Kg × base rate × (1 + modulation for the rating) (Denmark). Integrated parts count in the main part's
    material."""
    rating = _rating(regime, rates, c)
    per = 1e3 if regime.unit == "kg" else 1e6
    kg = (units * c["weight"]) / per
    material = c.get("dkMaterial") or c["material"]
    base = rates.rate(material)
    mod = (rates.modulation or {}).get(rating or "", 0)
    rate = base * (1 + mod)
    if uplift:
        rate = rate * (1 + uplift / 100)
    return {
        "units": units,
        "kg": kg,
        "rating": rating,
        "material": material,
        "base": base,
        "mod": mod,
        "rate": rate,
        "fee": kg * rate,
    }


CALCULATORS: dict[str, Calculator] = {
    "weight_rate_by_rating": weight_rate_by_rating,
    "weight_rate_modulated": weight_rate_modulated,
}


def calculate(
    skus: list[dict[str, Any]],
    registry: Registry,
    markets: list[str],
    *,
    on: date | None = None,
    overrides: dict[str, dict[str, Any]] | None = None,
    growth: dict[str, float] | None = None,
    uplift: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Fees for rated SKUs (``ratings.prepare`` first) in the given markets, with the rates in force ``on``.

    ``overrides``: ``{component id: {weight?, material?, ram?, dk?, recycled?, household?, facts?}}`` (a change
    to recycled content or facts re-rates the pack). ``growth``: ``{sku id: percent}`` on units in every market.
    ``uplift``: ``{market key or regime id: percent}`` on that regime's rates.
    """
    on = on or date.today()
    overrides = overrides or {}
    growth = growth or {}
    uplift = uplift or {}
    regimes = [(r, r.rate_set(on)) for r in registry.for_markets(markets)]
    regimes = [(r, s) for r, s in regimes if s is not None and r.kind in CALCULATORS]

    lines: list[dict[str, Any]] = []
    missing_weight = 0
    for s in skus:
        g = 1 + growth.get(s["id"], 0) / 100
        ov = {c["id"]: overrides[c["id"]] for c in s["components"] if c["id"] in overrides}
        rerate = rate_sku(s, ov) if any(o.get("recycled") is not None or o.get("facts") for o in ov.values()) else None
        for c0 in s["components"]:
            rr = rerate.get(c0["id"]) if rerate else None
            c = {
                **c0,
                **({"ram": rr["uk"], "ram2027": rr["uk27"], "dk": rr["dk"]} if rr else {}),
                **ov.get(c0["id"], {}),
            }
            if c.get("weight") is None or not c.get("material"):
                missing_weight += 1
                continue
            line: dict[str, Any] = {
                "id": c["id"],
                "sku": s["id"],
                "skuName": s.get("name"),
                "name": c.get("name"),
                "material": c.get("material"),
                "weight": c.get("weight"),
                "recycled": c.get("recycled"),
                "level": c.get("level"),
                "household": c.get("household") is not False,
            }
            for r, rates in regimes:
                units = (s.get("units") or {}).get(r.country, 0) * g
                u = uplift.get(r.key, uplift.get(r.id, 0))
                line[r.key] = CALCULATORS[r.kind](r, rates, c, units, u)
            lines.append(line)

    out: dict[str, Any] = {"lines": lines}
    by_sku: dict[str, dict[str, float]] = {}
    total_gbp = 0.0
    markets_out = []
    for r, rates in regimes:
        total = 0.0
        for line in lines:
            total += line[r.key]["fee"]
        out[r.key] = total
        total_gbp += registry.convert(total, r.currency, "GBP")
        markets_out.append(
            {
                "key": r.key,
                "regime": r.id,
                "name": r.name,
                "country": r.country,
                "currency": r.currency,
                "unit": r.unit,
                "rating": rates.rating or r.rating,
                "rates_from": rates.valid_from.isoformat(),
                "rates_status": rates.status,
                "rates_note": rates.note,
                "fee": total,
            }
        )
    for line in lines:
        b = by_sku.setdefault(line["sku"], {r.key: 0.0 for r, _ in regimes})
        for r, _ in regimes:
            b[r.key] += line[r.key]["fee"]
    out["bySku"] = by_sku
    out["totalGBP"] = total_gbp
    out["markets"] = markets_out
    out["on"] = on.isoformat()
    out["fx"] = {"date": registry.fx_date.isoformat() if registry.fx_date else None, "per_eur": registry.fx}
    out["missing_weight"] = missing_weight
    return out
