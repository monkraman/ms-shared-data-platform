"""Parity test for hotspots and fee-drill records (T30) against Traces' JS output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules import fees
from app.modules.hotspots import compute_hotspots
from tests.test_fees import ON, REGISTRY, _skus

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "seeds" / "khc" / "expected_hotspots.json").read_text(encoding="utf-8"))


def test_hotspots_match_traces_frontend() -> None:
    skus = _skus()
    fees_out = fees.calculate(skus, REGISTRY, ["UK", "DK"], on=ON)
    got = compute_hotspots(fees_out, skus, REGISTRY.fx)

    assert got["choices"] == ["dk", "uk", "both"]
    for market in ("uk", "dk", "both"):
        exp = EXPECTED["markets"][market]
        act = got["markets"][market]
        assert act["fee"] == pytest.approx(exp["fee"], rel=1e-6)
        assert act["kg"] == pytest.approx(exp["kg"], rel=1e-6)
        assert act["packs"] == pytest.approx(exp["packs"], rel=1e-6)
        assert act["perK"] == pytest.approx(exp["perK"], rel=1e-6)
        assert act["bar"] == pytest.approx(exp["bar"], rel=1e-6)
        assert act["inBand"] == exp["inBand"]
        assert act["overBar"] == exp["overBar"]
        assert act["hotShare"] == pytest.approx(exp["hotShare"], rel=1e-6)
        assert [(h["id"], h["cls"], h["driver"]["k"]) for h in act["hot"]] == [
            (h["id"], h["cls"], h["driver"]["k"]) for h in exp["hot"]
        ]

    assert len(got["records"]) == len(EXPECTED["records"])
    for act_r, exp_r in zip(got["records"], EXPECTED["records"], strict=True):
        assert act_r["comp"] == exp_r["comp"]
        assert act_r["market"] == exp_r["market"]
        assert act_r["units"] == pytest.approx(exp_r["units"], rel=1e-6)
        assert act_r["t"] == pytest.approx(exp_r["t"], rel=1e-6)
        assert act_r["fee"] == pytest.approx(exp_r["fee"], rel=1e-6)
