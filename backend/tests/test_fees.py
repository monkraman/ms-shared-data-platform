"""The fee engine and ratings give exactly what the Traces frontend shows (no database).

``seeds/khc/expected_fees.json`` is the frontend's own ``calc()`` and ``ratePack()`` on the Kraft Heinz data
(``scripts/make_expected_fees.mjs``); the backend works from the stored catalogue and the regime registry.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from app.catalog import client_view
from app.modules import fees
from app.modules.ratings import prepare
from tests.test_client_view import SEED, _stored

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "seeds" / "khc" / "expected_fees.json").read_text(encoding="utf-8"))
REGISTRY = fees.registry_from_json(
    json.loads((ROOT / "seeds" / "regimes" / "regimes.json").read_text(encoding="utf-8"))
)
ON = date(2026, 11, 30)  # Traces shows the 2026-27 UK fees


def _skus() -> list[dict]:
    """The catalogue with the corrections its evidence supports and gap estimates applied: the frontend's fees
    use the corrected weights (H1 50 g, not 48 g) and estimated values (B2 3 g, B4 350 g, A2 Plastic), which
    the backend uses once a person approves/accepts them (B3c)."""
    fixture = json.loads(SEED.read_text(encoding="utf-8"))
    corrected = {
        c["component_id"]: float(json.loads(c["x_evidence"])["weight_g"]["value"])
        for p in fixture["products"]
        for c in p["components"]
        if "weight_g" in json.loads(c.get("x_evidence") or "{}")
    }
    issues = json.loads((ROOT / "seeds" / "khc" / "expected_issues.json").read_text(encoding="utf-8"))
    est_weight: dict[str, float] = {}
    est_material: dict[str, str] = {}
    for mk_data in issues.values():
        for g in mk_data["gaps"]:
            if g.get("est"):
                if g["field"] == "weight_g":
                    est_weight[g["rid"]] = g["est"]["value"]
                elif g["field"] == "material":
                    est_material[g["rid"]] = g["est"]["value"]
    products, partners = _stored(fixture)
    skus = client_view.catalogue(products, partners, ["UK", "DK"])["skus"]
    for s in skus:
        for c in s["components"]:
            if c["id"] in corrected:
                c["weight"] = int(corrected[c["id"]]) if corrected[c["id"]].is_integer() else corrected[c["id"]]
            if c["id"] in est_weight:
                w = est_weight[c["id"]]
                if c.get("piece"):
                    c["piece"]["weight"] = w
                else:
                    c["weight"] = w
            if c["id"] in est_material:
                c["material"] = est_material[c["id"]]
    return prepare(skus)


SKUS = _skus()


def test_ratings_match_the_frontend() -> None:
    got = {c["id"]: c for s in SKUS for c in s["components"]}
    assert set(got) == set(EXPECTED["ratings"])
    for cid, e in EXPECTED["ratings"].items():
        c = got[cid]
        assert (c["weight"], c["ram"], c["dk"], c["ram2027"], c["dkMaterial"], c["ratedBy"]["item"]) == (
            e["weight"],
            e["uk"],
            e["dk"],
            e["uk27"],
            e["dkMaterial"],
            e["item"],
        ), cid


def _options(opts: dict) -> dict:
    """The frontend's calc() options as the backend takes them."""
    overrides = copy.deepcopy(opts.get("overrides", {}))
    if opts.get("f1"):  # flag F1 confirmed: the Salad Cream bottle is 25.8 g
        overrides.setdefault("A1", {})["weight"] = 25.8
    return {
        "overrides": overrides,
        "growth": opts.get("growth", {}),
        "uplift": {"uk": opts["ukUplift"]} if opts.get("ukUplift") else {},
    }


@pytest.mark.parametrize("case", sorted(EXPECTED["fees"]))
def test_fees_match_the_frontend(case: str) -> None:
    e = EXPECTED["fees"][case]
    got = fees.calculate(copy.deepcopy(SKUS), REGISTRY, ["UK", "DK"], on=ON, **_options(e["options"]))
    assert got["uk"] == pytest.approx(e["uk"], rel=1e-12)
    assert got["dk"] == pytest.approx(e["dk"], rel=1e-12)
    assert got["totalGBP"] == pytest.approx(e["totalGBP"], rel=1e-12)
    assert set(got["bySku"]) == set(e["bySku"])
    for sku, by in e["bySku"].items():
        assert got["bySku"][sku] == pytest.approx(by, rel=1e-12), sku
    assert len(got["lines"]) == len(e["lines"])
    for g, x in zip(got["lines"], e["lines"], strict=True):
        assert (g["id"], g["sku"], g["weight"], g["household"]) == (x["id"], x["sku"], x["weight"], x["household"])
        for k in ("uk", "dk"):
            for field, want in x[k].items():
                have = g[k][field]
                ok = have == want if isinstance(want, str) else have == pytest.approx(want, rel=1e-12)
                assert ok, (case, g["id"], k, field, have, want)


def test_rates_follow_their_dates() -> None:
    year1 = fees.calculate(copy.deepcopy(SKUS), REGISTRY, ["UK"], on=date(2025, 6, 1))
    a1 = next(line for line in year1["lines"] if line["id"] == "A1")
    assert a1["uk"]["rate"] == 423  # flat 2025-26 base fee, not the rating's
    assert "dk" not in year1  # the market list decides which regimes are worked out
    assert year1["markets"][0]["rates_status"] == "published"


def test_a_new_country_is_data_only() -> None:
    data = json.loads((ROOT / "seeds" / "regimes" / "regimes.json").read_text(encoding="utf-8"))
    dk = next(r for r in data["regimes"] if r["id"] == "epr-dk")
    data["regimes"].append({**copy.deepcopy(dk), "id": "epr-se", "name": "EPR Sweden", "country": "SE"})
    registry = fees.registry_from_json(data)
    skus = copy.deepcopy(SKUS)
    for s in skus:
        s["units"]["SE"] = s["units"].get("DK", 0)
    got = fees.calculate(skus, registry, ["UK", "DK", "SE"], on=ON)
    assert got["se"] == pytest.approx(got["dk"])
    assert [m["key"] for m in got["markets"]] == ["uk", "dk", "se"]


def test_missing_weight_is_skipped_and_counted() -> None:
    raw_products, partners = _stored(json.loads(SEED.read_text(encoding="utf-8")))
    raw_skus = prepare(client_view.catalogue(raw_products, partners, ["UK", "DK"])["skus"])
    got = fees.calculate(raw_skus, REGISTRY, ["UK", "DK"], on=ON)
    # A2 (missing material), B2 (missing weight), B4 (missing weight) are skipped, not treated as 0
    assert got["missing_weight"] == 3
    assert {line["id"] for line in got["lines"]}.isdisjoint({"A2", "B2", "B4"})
