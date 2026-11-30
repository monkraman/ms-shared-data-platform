"""The Traces catalogue shape, built from the KHC seed (no database needed)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.catalog import client_view
from app.catalog.service import merge

SEED = Path(__file__).resolve().parent.parent / "seeds" / "khc" / "catalogue.json"


def _stored(fixture: dict) -> tuple[list, list]:
    products = []
    for p in fixture["products"]:
        comps = [
            SimpleNamespace(
                code=c["component_id"], fields=merge({}, {k: v for k, v in c.items() if k != "component_id"})
            )
            for c in p["components"]
        ]
        sales = [SimpleNamespace(fields=merge({}, {k: v for k, v in s.items() if k != "id"})) for s in p["sales"]]
        fields = merge({}, p["product_fields"])
        products.append(SimpleNamespace(sku=p["sku"], fields=fields, components=comps, sales=sales))
    partners = [SimpleNamespace(**p) for p in fixture["partners"]]
    return products, partners


def test_catalogue_round_trips_the_khc_seed() -> None:
    fixture = json.loads(SEED.read_text(encoding="utf-8"))
    products, partners = _stored(fixture)
    out = client_view.catalogue(products, partners, ["UK", "DK"])

    assert len(out["skus"]) == 8
    assert len(out["vendors"]) == 12 and len(out["plants"]) == 4
    a = next(s for s in out["skus"] if s["code"] == "KHC-SALAD-425")
    assert a["id"] == "A" and a["units"] == {"UK": 8_800_000, "DK": 3_400_000}
    assert a["plants"] == {"UK": "ELS", "DK": "ELS"}
    bottle = a["components"][0]
    assert bottle["weight"] == 24 and bottle["vendor"] == "V-FILM" and bottle["plastic"] == "Rigid"
    assert bottle["rate"]["f"]["polymer"] == "PP"

    beanz = next(s for s in out["skus"] if s["code"] == "KHC-BEAN-415")
    assert beanz["units"]["DK"] == 0
    wrap = next(c for s in out["skus"] for c in s["components"] if c["id"] == "B4")
    assert wrap["piece"] == {"weight": None, "units": 1440, "per": "pallet"} and wrap["household"] is False
    film = next(v for v in out["vendors"] if v["id"] == "V-FILM")
    assert film["city"] == "Łódź" and film["cc"] == "PL" and film["country"] == "Poland"
