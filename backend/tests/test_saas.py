"""Multi-tenant SaaS: what one client has never reaches another, and nothing shared names a client (no database).

Kraft Heinz is the first client, so its data is everywhere in the seeds. These tests run the same code for a
second, made-up client and check the shared reference, so KHC work cannot turn into KHC-only code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from app.api.v1.client import _markets, fill_company
from app.catalog import client_view
from app.catalog.service import merge
from app.client.areas import reference
from app.modules import fees
from app.modules.ratings import prepare
from app.quality import standard

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = fees.registry_from_json(json.loads((ROOT / "seeds" / "regimes" / "regimes.json").read_text("utf-8")))
CLIENT_WORDS = re.compile(r"Kraft|Heinz|khc\.|KHC-|Salad Cream|Ketchup|Beanz|Esbjerg|\bV-[A-Z]{3,}|Anna Morgan")


def _product(sku: str, components: list[dict], sales: list[dict]) -> SimpleNamespace:
    comps = [
        SimpleNamespace(code=c["component_id"], fields=merge({}, {k: v for k, v in c.items() if k != "component_id"}))
        for c in components
    ]
    lines = [SimpleNamespace(fields=merge({}, s)) for s in sales]
    return SimpleNamespace(
        sku=sku, fields=merge({}, {"product_name": sku, "x_ref": sku}), components=comps, sales=lines
    )


# A Danish-only client with one jar: its own SKU, components, market and a defect of its own.
NORDIC = [
    _product(
        "NF-JAM-400",
        [
            {
                "component_id": "J1",
                "component_name": "Jar",
                "material": "Glass",
                "weight_g": 180,
                "units_per_pack": 1,
                "recycled_content_pct": 140,
                "x_rate": json.dumps({"role": "main", "kind": "body", "f": {"glass": "soda-lime"}}),
            },
            {
                "component_id": "J2",
                "component_name": "Lid",
                "material": "Steel",
                "weight_g": 9,
                "units_per_pack": 1,
                "x_rate": json.dumps({"role": "separate", "kind": "lid", "f": {}}),
            },
        ],
        [{"market": "DK", "period": "2026-H2", "channel": "Household", "units_placed": 1000000, "units_exported": 0}],
    )
]


def test_shared_reference_names_no_client() -> None:
    for section, data in reference().items():
        hits = CLIENT_WORDS.findall(json.dumps(data, ensure_ascii=False))
        assert not hits, (section, sorted(set(hits)))
    plat_obs = json.loads((ROOT / "seeds" / "regimes" / "obligations.json").read_text("utf-8"))
    assert not CLIENT_WORDS.findall(json.dumps(plat_obs, ensure_ascii=False))


def test_shared_text_takes_each_clients_name() -> None:
    flows = reference()["flows"]
    assert "{company}" in json.dumps(flows)
    assert "Nordic Foods" in json.dumps(fill_company(flows, "Nordic Foods"), ensure_ascii=False)
    assert "{company}" not in json.dumps(fill_company(flows, "Nordic Foods"))


def test_markets_come_from_the_workspace_only() -> None:
    assert _markets(SimpleNamespace(countries=["dk"])) == ["DK"]
    assert _markets(SimpleNamespace(countries=[])) == []
    assert _markets(None) == []


def test_a_second_client_gets_its_own_fees() -> None:
    skus = prepare(client_view.catalogue(NORDIC, [], ["DK"])["skus"])
    got = fees.calculate(skus, REGISTRY, ["DK"])
    assert [m["key"] for m in got["markets"]] == ["dk"] and "uk" not in got
    assert {line["sku"] for line in got["lines"]} == {"NF-JAM-400"}
    jar = next(line for line in got["lines"] if line["id"] == "J1")
    assert jar["dk"]["kg"] == 180_000 and jar["dk"]["fee"] > 0


def test_a_second_client_gets_its_own_issues() -> None:
    got = standard.issues(NORDIC, ["DK"])
    assert set(got) == {"DK"}
    assert [(f["rule"], f["rid"]) for f in got["DK"]["findings"]] == [("V33", "J1")]
    # a client with no markets set gets no rules run, not another client's
    assert standard.issues(NORDIC, []) == {}


def test_shared_horizon_lead_classes_have_no_client_names() -> None:
    text = (ROOT / "seeds" / "regimes" / "horizon_lead.json").read_text(encoding="utf-8").lower()
    for bad in ("heinz", "kraft", "traces"):
        assert bad not in text


def test_store_names_name_no_client() -> None:
    from app.client.areas import STATE, screens

    for name in STATE:
        assert not re.search(r"khc|kh-|kraft|heinz", name, re.I), name
    for screen in screens().values():
        assert set(screen["state"]) <= set(STATE), screen["state"]
