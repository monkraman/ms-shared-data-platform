"""Write-back CSV export, Snowflake read-only guard, and sync reconciliation tests (no database needed)."""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import ProblemError
from app.ingestion.writeback import WritebackItem, export_csv, reconcile_on_sync


def test_writeback_csv_and_sync_reconciliation() -> None:
    tid = uuid.uuid4()
    sap = WritebackItem(
        id=uuid.uuid4(),
        tenant_id=tid,
        rid="MAT-1001",
        sku="KHC-KET-460",
        field="weight_g",
        system_value="48",
        platform_value="50",
        why="Spec sheet",
        system="sap",
        status="accepted",
    )
    t1 = WritebackItem(
        id=uuid.uuid4(),
        tenant_id=tid,
        rid="D1",
        sku="KHC-KET-910",
        field="recycled_content_pct",
        system_value="250",
        platform_value="25",
        why="Typo",
        system="trace_one",
        status="accepted",
    )

    sap_csv = export_csv([sap, t1], "sap")
    assert sap_csv.startswith("material_number,sku,field,old_value,new_value,why")
    assert "MAT-1001,KHC-KET-460,weight_g,48,50,Spec sheet" in sap_csv
    assert sap.status == "sent" and t1.status == "accepted"

    t1_csv = export_csv([sap, t1], "trace_one")
    assert t1_csv.startswith("component_id,sku,field,current_value,new_value,why")
    assert "D1,KHC-KET-910,recycled_content_pct,250,25,Typo" in t1_csv
    assert t1.status == "sent"

    with pytest.raises(ProblemError):
        export_csv([sap], "snowflake")

    res = reconcile_on_sync([sap, t1], "trace_one", {("D1", "recycled_content_pct"): "25"})
    assert res == {"confirmed": 1, "still_old": 0} and t1.status == "confirmed"

    res_old = reconcile_on_sync([sap], "sap", {("MAT-1001", "weight_g"): "48"})
    assert res_old == {"confirmed": 0, "still_old": 1} and sap.status == "still_old"
