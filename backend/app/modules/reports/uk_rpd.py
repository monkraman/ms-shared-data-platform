"""UK EPR Report Packaging Data (RPD) file generator and Defra checks (B6 T23).

Direct port of the Traces frontend's ``src/data/rpdRules.js`` (Defra Packaging Data File
Generator v2.2 rules). Checked against the frontend's own ``rpdFile()`` output by
``tests/test_uk_rpd.py``.
"""

from __future__ import annotations

import csv
import io
from typing import Any

RPD_COLUMNS = [
    "organisation_id",
    "subsidiary_id",
    "organisation_size",
    "submission_period",
    "packaging_activity",
    "packaging_type",
    "packaging_class",
    "packaging_material",
    "packaging_material_subtype",
    "from_country",
    "to_country",
    "packaging_material_weight",
    "packaging_material_units",
    "transitional_packaging_units",
    "ram_rag_rating",
]

SMALL_ANNUAL = {"2024-P0", "2025-P0"}
LARGE_HALF = {"2025-H1", "2025-H2", "2026-H1", "2026-H2"}
PARTS_2024 = {"2024-P1", "2024-P2", "2024-P3", "2024-P4"}
PLASTIC_SUBTYPES = {"Rigid", "Flexible"}

MATERIAL_CODE = {
    "Plastic": "PL",
    "Glass": "GL",
    "Steel": "ST",
    "Paper and card": "PC",
    "Aluminium": "AL",
    "Fibre composite": "FC",
    "Fibre-based composite": "FC",
    "Wood": "WD",
    "Other": "OT",
}
CLASS_CODE = {"Primary": "P1", "Secondary": "P2", "Shipment": "P3", "Tertiary": "P4"}
RAM_CODE = {"Red": "R", "Amber": "A", "Green": "G"}
SIZE_CODE = {"Large": "L", "Small": "S", "L": "L", "S": "S"}


def _blank(v: Any) -> bool:
    return v is None or v == "" or v == 0


def _code(v: Any) -> str:
    s = str(v if v is not None else "").strip()
    a, b = s.find("("), s.find(")")
    return s[a + 1 : b] if a >= 0 and b > a else s


def _is_error(v: Any) -> bool:
    return isinstance(v, str) and "Error" in v


def _whole(v: Any) -> bool:
    try:
        n = float(v)
        return n.is_integer() and n > 0
    except (TypeError, ValueError):
        return False


def rpd_row(inp: dict[str, Any]) -> dict[str, Any]:
    size = "" if _blank(inp.get("size")) else _code(inp.get("size"))
    period = "" if _blank(inp.get("period")) else _code(inp.get("period"))
    act = "" if _blank(inp.get("activity")) else _code(inp.get("activity"))
    ptype = "" if _blank(inp.get("type")) else _code(inp.get("type"))
    cls = "" if _blank(inp.get("cls")) else _code(inp.get("cls"))
    mat = "" if _blank(inp.get("material")) else _code(inp.get("material"))
    sub = "" if _blank(inp.get("subtype")) else str(inp.get("subtype")).strip()
    frm = "" if _blank(inp.get("from")) else _code(inp.get("from"))
    to = "" if _blank(inp.get("to")) else _code(inp.get("to"))
    o: dict[str, Any] = {}

    org = str(inp.get("orgId") if inp.get("orgId") is not None else "").strip()
    o["organisation_id"] = "Error: Org ID Missing" if not org else ("Error: Invalid Org ID" if len(org) != 6 else org)
    o["subsidiary_id"] = "" if _blank(inp.get("subsidiaryId")) else str(inp.get("subsidiaryId"))
    o["organisation_size"] = size if size else "Error: Org Size Missing"
    c_size = o["organisation_size"]

    if c_size == "L" and period in SMALL_ANNUAL:
        o["submission_period"] = f"Error: Only Small Producers (S) can select {period} submission periods"
    elif c_size == "S" and period in LARGE_HALF:
        o["submission_period"] = f"Error: Only Large Producers (L) can select {period} submission periods"
    elif c_size == "S" and period in PARTS_2024:
        o["submission_period"] = "Error: Small Producers (S) can select only 2024-P0 submission period"
    elif not period:
        o["submission_period"] = "Error: Period Missing"
    else:
        o["submission_period"] = period

    if not ptype:
        o["packaging_type"] = "Error: Pack Type Missing"
    elif c_size == "S" and period in SMALL_ANNUAL and ptype not in ("SP", "HDC"):
        o["packaging_type"] = "Error: Small Org only allowed SP or HDC"
    elif act and ptype == "OW":
        o["packaging_type"] = "Error: OW Invalid if Packaging Activity Not Empty"
    elif not act and ptype not in ("CW", "OW"):
        o["packaging_type"] = "Error: Pkg Activity Blank can only use OW/CW"
    elif c_size == "L" and ptype == "SP":
        o["packaging_type"] = "Error: Large Org not allowed SP"
    elif act == "OM" and ptype == "HDC":
        o["packaging_type"] = "Error: OM and HDC combination not allowed"
    else:
        o["packaging_type"] = ptype
    f_type = o["packaging_type"]

    if act and f_type in ("CW", "OW"):
        o["packaging_activity"] = "Error: Packaging Activity not blank for OW/CW"
    elif ptype == "OW":
        o["packaging_activity"] = ""
    elif not size:
        o["packaging_activity"] = "Error: Org Size Missing"
    elif not act and c_size == "L":
        o["packaging_activity"] = ""
    elif not act and c_size == "S":
        o["packaging_activity"] = "Error: Pkg Activity Missing"
    elif act == "OM" and ptype == "HDC":
        o["packaging_activity"] = "Error: OM and HDC combination not allowed"
    else:
        o["packaging_activity"] = act
    e_act = o["packaging_activity"]

    wrong = "Error: Incorrect Class for Type"
    if (
        e_act == "OM"
        and cls != "P6"
        or e_act != "OM"
        and f_type == "SP"
        and cls not in ("P1", "P2", "P3", "P4")
        or e_act != "OM"
        and f_type == "HH"
        and cls not in ("P1", "P3")
        or e_act != "OM"
        and f_type in ("HH", "NH")
        and act == "OM"
        and cls != "P6"
        or e_act != "OM"
        and f_type == "RU"
        and cls not in ("P1", "P5")
        or e_act != "OM"
        and f_type == "NH"
        and cls not in ("P1", "P2", "P3", "P4")
        or e_act != "OM"
        and f_type == "CW"
        and cls != "O1"
        or e_act != "OM"
        and f_type == "OW"
        and cls != "O2"
        or e_act != "OM"
        and f_type == "PB"
        and cls != "B1"
        or e_act != "OM"
        and not cls
        and f_type not in ("HDC", "NDC", "SP")
    ):
        o["packaging_class"] = wrong
    elif e_act != "OM" and cls and f_type in ("HDC", "NDC"):
        o["packaging_class"] = "Error: Pkg Class Not Required"
    else:
        o["packaging_class"] = cls

    if not mat:
        o["packaging_material"] = "Error: Packaging material is empty"
    elif ptype in ("NDC", "HDC") and mat not in ("AL", "GL", "ST", "PL"):
        o["packaging_material"] = "Error: Invalid Material for Drinks Container"
    else:
        o["packaging_material"] = mat
    h_mat = o["packaging_material"]

    needs_plastic_sub = size == "L" and period in LARGE_HALF and ptype in ("HH", "PB") and mat == "PL"
    if c_size == "S" and period == "2024-P0" and ptype in ("SP", "HDC") and mat == "PL" and sub:
        o["packaging_material_subtype"] = "Error: Should be BLANK"
    elif needs_plastic_sub and not sub:
        o["packaging_material_subtype"] = "Error: Missing Plastic material subtype"
    elif sub and h_mat != "OT" and not needs_plastic_sub:
        o["packaging_material_subtype"] = "Error: Should be BLANK"
    elif needs_plastic_sub and sub not in PLASTIC_SUBTYPES:
        o["packaging_material_subtype"] = "Error: Invalid plastic material subtype"
    elif sub in PLASTIC_SUBTYPES:
        o["packaging_material_subtype"] = sub
    elif not sub and h_mat == "OT":
        o["packaging_material_subtype"] = "Error: Sub Material Missing"
    else:
        o["packaging_material_subtype"] = sub

    if f_type in ("CW", "OW") and not frm:
        o["from_country"] = "Error: Nation Missing"
    elif not frm:
        o["from_country"] = ""
    elif frm == to:
        o["from_country"] = "Error: Nation cannot be same"
    elif f_type not in ("OW", "CW"):
        o["from_country"] = "Error: Nation not required"
    else:
        o["from_country"] = frm
    j_from = o["from_country"]

    if not to:
        o["to_country"] = ""
    elif j_from == "":
        o["to_country"] = "Error: Remove To Nation or add From Nation"
    elif _is_error(j_from):
        o["to_country"] = j_from
    else:
        o["to_country"] = to

    kg = inp.get("kg")
    if _blank(kg):
        o["packaging_material_weight"] = "Error: Quantity Missing"
    elif not _whole(kg):
        o["packaging_material_weight"] = "Error: Enter a whole number greater than 0"
    else:
        o["packaging_material_weight"] = int(float(kg))

    drinks = f_type in ("HDC", "NDC")
    units = inp.get("units")
    if _blank(units) and drinks:
        o["packaging_material_units"] = "Error: Quantity Missing"
    elif not _blank(units) and not drinks:
        o["packaging_material_units"] = "Error: Should be BLANK"
    elif _blank(units):
        o["packaging_material_units"] = ""
    elif not _whole(units):
        o["packaging_material_units"] = "Error: Enter a whole number greater than 0"
    else:
        o["packaging_material_units"] = int(float(units))

    tk = inp.get("transitionalKg")
    o["transitional_packaging_units"] = "" if _blank(tk) else (int(float(tk)) if float(tk).is_integer() else float(tk))

    ram = inp.get("ram")
    if _blank(ram):
        o["ram_rag_rating"] = ""
    elif (
        size != "L"
        or ptype not in ("HH", "PB", "HDC")
        or period not in LARGE_HALF
        or (c_size == "S" and period == "2024-P0" and ptype in ("SP", "HDC"))
    ):
        o["ram_rag_rating"] = "Error: Should be BLANK"
    else:
        o["ram_rag_rating"] = _code(ram)

    values = [o[k] for k in RPD_COLUMNS]
    errors = [{"column": k, "message": o[k]} for k in RPD_COLUMNS if _is_error(o[k])]
    return {"values": values, "errors": errors}


def rpd_file(inputs: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [rpd_row(i) for i in inputs]
    errors = [{"row": n + 1, **e} for n, r in enumerate(rows) for e in r["errors"]]
    return {"header": RPD_COLUMNS, "rows": [r["values"] for r in rows], "errors": errors, "ok": len(errors) == 0}


def rpd_inputs_from_lines(
    lines: list[dict[str, Any]],
    *,
    org_id: str,
    size: str = "L",
    period: str,
    activity: str = "SO",
    ptype: str = "HH",
    share: float = 0.5,
    comp_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group fee lines into Defra RPD input rows (matches ``rpdInputsFromLines`` in ``rpdRules.js``)."""
    grouped: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for line in lines:
        if "uk" not in line:
            continue
        c = comp_by_id.get(line["id"], {})
        mat = MATERIAL_CODE.get(line.get("material", ""), line.get("material", ""))
        row_type = "NH" if c.get("household") is False else ptype
        cls = CLASS_CODE.get(c.get("level", ""), c.get("level", ""))
        subtype = (c.get("plastic") or "") if mat == "PL" else ""
        ram = RAM_CODE.get(line["uk"].get("rating") or "", line["uk"].get("rating") or "")
        key = (row_type, cls, mat, subtype, ram)
        kg = float(line["uk"]["tonnes"]) * 1000 * share
        if key in grouped:
            grouped[key]["kg"] += kg
        else:
            grouped[key] = {
                "orgId": org_id,
                "subsidiaryId": "",
                "size": size,
                "period": period,
                "activity": activity,
                "type": row_type,
                "cls": cls,
                "material": mat,
                "subtype": subtype,
                "from": "",
                "to": "",
                "kg": kg,
                "units": "",
                "transitionalKg": "",
                "ram": ram,
            }
    return [{**r, "kg": int(r["kg"] + 0.5) if r["kg"] >= 0 else int(r["kg"] - 0.5)} for r in grouped.values()]


def to_csv(rpd_out: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(rpd_out["header"])
    w.writerows(rpd_out["rows"])
    return buf.getvalue()
