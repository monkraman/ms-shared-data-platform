"""The validation standard, run on the stored Kraft Heinz data, finds what the Traces frontend shows (no database).

``seeds/khc/expected_issues.json`` is the frontend's own list (``dpSample.js``, by
``scripts/make_expected_fees.mjs``); the seed holds the values as the source systems give them
(``scripts/make_khc_seed.mjs``), so these issues must come out of the data, not out of a list.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.quality import standard
from tests.test_client_view import SEED, _stored

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "seeds" / "khc" / "expected_issues.json").read_text(encoding="utf-8"))
PRODUCTS, _ = _stored(json.loads(SEED.read_text(encoding="utf-8")))

# Where the backend differs from the frontend's list, on purpose:
#   V16 on G2: "Paper and card" is the agreed material name (30 Nov 2026), not a wrong value.
#   V120 on H1: 48 g against a 50 g spec sheet is 4%, inside the rule's 20%; the frontend flags it anyway.
#   V22 on F3 in the UK: the UK needs the material split too (DP08) and F is sold there; the frontend lists
#   it for Denmark only.
#   V18 on B4 ("PE"), F3 ("metallised PP"), G3 ("PE"): real polymer values not in the standard's allowed list
#   (PET, HDPE, PP, LDPE, PS, PVC, Other); the frontend's hand-written dpSample.js omits them.
NOT_FLAGGED = {("V16", "G2"), ("V120", "H1")}
ALSO_FLAGGED = {
    "UK": {("V22", "F3"), ("V18", "B4"), ("V18", "F3"), ("V18", "G3")},
    "DK": {("V18", "B4"), ("V18", "F3")},
}
ALSO_SUGGESTED = {"UK": {"F3"}, "DK": set()}


def _key(x: dict) -> tuple:
    return (x["rule"], x["rid"], x["field"], x["value"])


def test_findings_come_out_of_the_data() -> None:
    got = standard.issues(PRODUCTS, ["UK", "DK"])
    for mk, e in EXPECTED.items():
        want = {_key(f) for f in e["findings"] if (f["rule"], f["rid"]) not in NOT_FLAGGED}
        extra = {(f["rule"], f["rid"]) for f in got[mk]["findings"]} - {(f["rule"], f["rid"]) for f in e["findings"]}
        assert extra == ALSO_FLAGGED[mk], mk
        assert {_key(f) for f in got[mk]["findings"] if (f["rule"], f["rid"]) not in extra} == want, mk


def test_suggestions_come_from_the_evidence() -> None:
    got = standard.issues(PRODUCTS, ["UK", "DK"])
    for mk, e in EXPECTED.items():
        want = {
            (s["rid"], s["field"], s["from"], s["to"])
            for s in e["suggestions"]
            if (s["rule"], s["rid"]) not in NOT_FLAGGED
        }
        extra = {s["rid"] for s in got[mk]["suggestions"]} - {s["rid"] for s in e["suggestions"]}
        assert extra == ALSO_SUGGESTED[mk], mk
        have = {(s["rid"], s["field"], s["from"], s["to"]) for s in got[mk]["suggestions"] if s["rid"] not in extra}
        assert have == want, mk


def test_rules_follow_markets_and_scope() -> None:
    got = standard.issues(PRODUCTS, ["UK", "DK"])
    # recycled content (V33) and heavy metals (V126) are EU rules: Denmark only
    assert not [f for f in got["UK"]["findings"] if f["rule"] in ("V33", "V126")]
    # Beanz (G) is sold in the UK only, so its findings are not Denmark's
    assert not [f for f in got["DK"]["findings"] if f["rid"].startswith("G")]


def test_every_rule_has_text_and_runnable_ones_have_a_checker() -> None:
    rules = standard.rules()
    assert len(rules) >= 119
    for r in rules:
        if r["run"]:
            assert r["run"]["check"] in standard.CHECKS, r["id"]
    assert set(standard.params()) <= {r["id"] for r in rules}


def test_new_checkers() -> None:
    # is_number (R2)
    assert standard.CHECKS["is_number"]("24.5", {}, {}) is None
    assert standard.CHECKS["is_number"]("12 g", {}, {}) is not None

    # range with min_exclusive (V25: weight > 0)
    assert standard.CHECKS["range"]("0.1", {}, {"min": 0, "min_exclusive": True}) is None
    assert standard.CHECKS["range"]("0", {}, {"min": 0, "min_exclusive": True}) is not None
    assert standard.CHECKS["range"]("0", {}, {"min": 0}) is None

    # required_if with blank_unless (V17: polymer blank unless material is Plastic)
    p = {"when_field": "material", "when_value": "Plastic", "blank_unless": True}
    assert standard.CHECKS["required_if"]("PP", {"material": {"value": "Plastic"}}, p) is None
    assert standard.CHECKS["required_if"]("PP", {"material": {"value": "Glass"}}, p) is not None

    # fraction (V123: 0 < x < 1)
    assert standard.CHECKS["fraction"]("0", {}, {}) is None
    assert standard.CHECKS["fraction"]("30", {}, {}) is None
    assert standard.CHECKS["fraction"]("0.3", {}, {}) is not None


# Gaps in expected_issues.json (dpSample.js) that are not checked across all records yet:
#   - material_split (A1): multi-material split only applies to composite packs, not mono-material components.
#   - recyclability_result (B3), heavy_metals_mgkg (C1): sparse fields (only defect records carry them in KHC seed).
#   - pfas_declaration_ref (A1), recycled_content_cert (B1, H1), facility_id (B4), epr_registration_number
#     (DK registration): document/company fields not stored on product/component records yet.
#   - sales_channel on G3: in the backend `channel` is a sales-line field, not a component field.
NOT_GAP_CHECKED = {
    ("A1", "material_split"),
    ("A1", "pfas_declaration_ref"),
    ("B1", "recycled_content_cert"),
    ("C1", "heavy_metals_mgkg"),
    ("B3", "recyclability_result"),
    ("H1", "recycled_content_cert"),
    ("B4", "facility_id"),
    ("DK registration", "epr_registration_number"),
    ("G3", "sales_channel"),
}


def test_gaps_come_out_of_the_data() -> None:
    got = standard.issues(PRODUCTS, ["UK", "DK"])
    for mk, e in EXPECTED.items():
        want = {
            (g["rid"], "channel" if g["field"] == "sales_channel" else g["field"])
            for g in e["gaps"]
            if (g["rid"], g["field"]) not in NOT_GAP_CHECKED
        }
        have = {(g["rid"], g["field"]) for g in got[mk]["gaps"]}
        assert have == want, mk
    # 0 counts as filled (R1); placeholders (N/A, -, TBD) count as missing
    assert not standard._is_missing({"units_exported": {"value": "0"}}, "units_exported")
    assert standard._is_missing({"material": {"value": "N/A"}}, "material")
    assert standard._is_missing({"material": {"value": "-"}}, "material")
    assert standard._is_missing({"material": {"value": "TBD"}}, "material")


def test_estimates_for_khc_gaps_and_rules() -> None:
    from types import SimpleNamespace

    from app.quality.estimates import estimate_gap

    got = standard.issues(PRODUCTS, ["UK", "DK"])
    uk_gaps = {(g["rid"], g["field"]): g["est"] for g in got["UK"]["gaps"]}
    assert uk_gaps[("A2", "material")] == {"value": "Plastic", "rule": "E05"}
    assert uk_gaps[("KHC-SALAD-425-UK-2026", "channel")] == {"value": "Household", "rule": "E11"}
    # Parity note vs dpSample.js:
    #   B2 weight_g: E01 gives 4.2 g (from sibling PP cap D2, V-CLOS); dpSample.js hand-wrote 3 g.
    #   B4 weight_g: E02 returns None (no other Tertiary component in catalogue.json); dpSample.js hand-wrote 350 g.
    assert uk_gaps[("B2", "weight_g")] == {"value": 4.2, "rule": "E01"}
    assert uk_gaps[("B4", "weight_g")] is None

    # Unit tests for E03, E04, E06, E07, E08
    est_rules = standard._config()["estimates"]
    carton = SimpleNamespace(
        fields={"component_name": {"value": "6-pack carton"}, "packaging_level": {"value": "Secondary"}}
    )
    assert estimate_gap(est_rules["units_per_pack"], "units_per_pack", "component", carton, None, PRODUCTS)["est"] == {
        "value": 6,
        "rule": "E03",
    }
    assert estimate_gap(est_rules["material"], "material", "component", carton, None, PRODUCTS)["est"] == {
        "value": "Paper and card",
        "rule": "E06",
    }
    primary = SimpleNamespace(fields={"component_name": {"value": "Cap"}, "packaging_level": {"value": "Primary"}})
    assert estimate_gap(est_rules["units_per_pack"], "units_per_pack", "component", primary, None, PRODUCTS)["est"] == {
        "value": 1,
        "rule": "E04",
    }
    b3 = next(c for p in PRODUCTS for c in p.components if c.code == "B3")
    assert estimate_gap(est_rules["recyclability_result"], "recyclability_result", "component", b3, None, PRODUCTS)[
        "est"
    ] == {"value": "Amber", "rule": "E08"}


def test_issue_actions_update_values_and_validate() -> None:
    import copy

    products = copy.deepcopy(PRODUCTS)
    # 1. Approve H1 correction (48 -> 50 g) with source="correction"
    applied = standard.approve_suggestion(products, ["UK", "DK"], "H1|weight_g")
    assert applied == "50"
    h1 = next(c for p in products for c in p.components if c.code == "H1")
    assert h1.fields["weight_g"]["value"] == "50"
    assert h1.fields["weight_g"]["source"] == "correction"

    # 2. Accept estimate on B2 weight_g sets source="estimate" and weight_source="Estimated"
    standard.apply_value(products, "B2", "weight_g", 4.2, source="estimate")
    b2 = next(c for p in products for c in p.components if c.code == "B2")
    assert b2.fields["weight_g"]["value"] == "4.2"
    assert b2.fields["weight_g"]["source"] == "estimate"
    assert b2.fields["weight_source"]["value"] == "Estimated"

    # 3. Validate before setting a value manually
    assert standard.validate_field("component", "recycled_content_pct", "250", {}) is not None
    assert standard.validate_field("component", "recycled_content_pct", "25", {}) is None

    # 4. Dismissed state hides the finding
    after = standard.issues(products, ["UK", "DK"], states={"D1|recycled_content_pct": "dismissed"})
    assert all(f["key"] != "D1|recycled_content_pct" for f in after["DK"]["findings"])
