"""The validation standard (V codes) run on the stored data: the backend's Data validation.

The rules' text comes from the Traces frontend's ``dpRules.js`` (``app/client/reference/traces.json``,
``rules.dpValidation``); their machine-readable parameters are in ``reference/standard_params.json``. Each rule
is one of the standard's rule types; each type is one checker below, so a new rule is data. A rule runs for a
market when its data point is one the market needs (``dpMap``) and its scope covers the market; it checks the
records of the SKUs sold there (components, the product, the market's sales lines).

``issues()`` returns the frontend's ``dpData`` shape: per market ``findings`` (values present but wrong) and
``suggestions`` (the correction the stored evidence supports, ``x_evidence``). Gaps (missing values) and
estimates come in B3b.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.fields import number, value
from app.catalog.service import set_values
from app.client.areas import reference
from app.core.tenancy import tenant_session
from app.quality.estimates import estimate_gap
from app.quality.models import ValidationRule

_logger = logging.getLogger(__name__)
_TTL_SECONDS = 60.0
_rules_cache: list[dict[str, Any]] | None = None
_rules_loaded_at: float = 0.0

_PARAMS = Path(__file__).resolve().parent / "reference" / "standard_params.json"
EU_SIX = {"DE", "DK", "ES", "FR", "IT", "NL"}
_SCOPE: dict[str, set[str] | None] = {
    "all": None,
    "eu": EU_SIX,
    "uk": {"UK"},
    "drs": {"UK", "DE", "DK", "NL"},
    "de": {"DE"},
    "fr": {"FR"},
    "it": {"IT"},
    "es": {"ES"},
}


@cache
def _config() -> dict[str, Any]:
    return json.loads(_PARAMS.read_text(encoding="utf-8"))


@cache
def params() -> dict[str, dict[str, Any]]:
    return _config()["rules"]


def rule_to_dict(r: ValidationRule) -> dict[str, Any]:
    """Convert a ``ValidationRule`` ORM row into the shape ``rules()`` returns."""
    run = {"on": r.on, "field": r.field, "check": r.kind, **(r.params or {})} if r.kind else None
    return {
        "id": r.code,
        "dp": r.dp,
        "title": r.name,
        "rule": r.description,
        "scope": r.scope,
        "sev": r.severity,
        "fail": r.fail,
        "tags": list(r.tags or []),
        "run": run,
    }


def reset_rules_cache() -> None:
    """Clear the in-process validation rules cache (for unit tests)."""
    global _rules_cache, _rules_loaded_at
    _rules_cache = None
    _rules_loaded_at = 0.0


async def refresh_rules(db: AsyncSession) -> None:
    """Reload active validation rules from the database into the module cache."""
    global _rules_cache, _rules_loaded_at
    rows = (
        await db.scalars(select(ValidationRule).where(ValidationRule.active.is_(True)).order_by(ValidationRule.code))
    ).all()
    _rules_cache = [rule_to_dict(r) for r in rows]
    _rules_loaded_at = time.monotonic()


async def ensure_fresh_rules() -> None:
    """Refresh validation rules if not loaded yet or older than 60 seconds."""
    if _rules_cache is not None and (time.monotonic() - _rules_loaded_at) < _TTL_SECONDS:
        return
    try:
        async with tenant_session(None, platform_access=True) as db:
            await refresh_rules(db)
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        _logger.debug("Validation rules cache refresh skipped (falling back to JSON): %s", exc)


def rules() -> list[dict[str, Any]]:
    """Every V code with its text, and its parameters when it can run."""
    if _rules_cache is not None:
        return _rules_cache
    p = params()
    return [{**r, "run": p.get(r["id"])} for r in reference()["rules"]["dpValidation"]]


def _scope_key(scope_text: str) -> str:
    """The standard stores scope as its label ("All 7 markets", "EU six", ...)."""
    labels = reference()["rules"]["SCOPE"]
    return next((k for k, v in labels.items() if v == scope_text), "all")


def applies(rule: dict[str, Any], market: str) -> bool:
    markets = _SCOPE.get(_scope_key(rule.get("scope", "")))
    needed = {d["id"] for d in reference()["data_points"]["dpMap"].get(market, [])}
    return (markets is None or market in markets) and rule["dp"] in needed


# ── Checkers, one per kind of check: (value text, record fields, params) → problem message or None ──
Checker = Callable[[str, Any, dict[str, Any]], str | None]


def _num(text: str) -> float | None:
    return number(text)


def _plain(n: float) -> str:
    return f"{n:,.0f}" if float(n).is_integer() else f"{n:,}"


def _digits(text: str, _: Any, p: dict[str, Any]) -> str | None:
    clean = re.sub(r"[\s-]", "", text)
    return (
        None
        if clean.isdigit() and len(clean) in p["lengths"]
        else f"{text} is not {', '.join(map(str, p['lengths']))} digits."
    )


def _gtin(text: str, _: Any, __: dict[str, Any]) -> str | None:
    d = re.sub(r"[\s-]", "", text)
    if not d.isdigit() or len(d) < 8:
        return None  # the format rule reports it
    body, check = d[:-1], int(d[-1])
    total = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(body)))
    return None if (10 - total % 10) % 10 == check else f"The check digit of {text} does not match."


def _integer(text: str, _: Any, __: dict[str, Any]) -> str | None:
    n = _num(text)
    return None if n is not None and float(n).is_integer() else f"{text} is not a whole number."


def _range(text: str, _: Any, p: dict[str, Any]) -> str | None:
    n = _num(text)
    if n is None:
        return f"{text} is not a number."
    lo, hi = p.get("min"), p.get("max")
    lo_excl = p.get("min_exclusive", False)
    # lo_excl: n must be strictly above lo (n > lo); otherwise n >= lo
    lo_fail = lo is not None and (n < lo if not lo_excl else n <= lo)
    hi_fail = hi is not None and n > hi
    if lo_fail or hi_fail:
        bounds = (
            f"{_plain(lo)}–{_plain(hi)}"
            if lo is not None and hi is not None
            else (
                f"above {_plain(lo)}"
                if lo_excl and lo is not None
                else f"at least {_plain(lo)}"
                if lo is not None
                else f"at most {_plain(hi)}"
            )
        )
        return f"{_plain(n)} is outside {bounds}."
    return None


def _list(text: str, _: Any, p: dict[str, Any]) -> str | None:
    return None if text in p["values"] else f'"{text}" is not an allowed value.'


def _flag(text: str, _: Any, p: dict[str, Any]) -> str | None:
    return f"{text}: flagged ahead of the deadline." if text in p["values"] else None


def _adds_up(text: str, _: Any, p: dict[str, Any]) -> str | None:
    parts = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
    total = sum(parts)
    if not parts or abs(total - p["total"]) <= p["tolerance"]:
        return None
    return f"The parts add up to {_plain(total)}; they must add up to {_plain(p['total'])}."


def _not_above(text: str, fields: Any, p: dict[str, Any]) -> str | None:
    n, other = _num(text), number(value(fields, p["other"]))
    if n is None or other is None or n <= other:
        return None
    return f"{_plain(n)} is above {p['other'].replace('_', ' ')} ({_plain(other)})."


def _near_evidence(text: str, fields: Any, p: dict[str, Any]) -> str | None:
    ev = _evidence(fields).get(p["field"])
    n, ref = _num(text), number(str(ev["value"])) if ev else None
    if n is None or not ref or abs(n - ref) / ref * 100 <= p["pct"]:
        return None
    return f"{_plain(n)} differs from {_plain(ref)} on the spec sheet by more than {p['pct']}%."


def _contains_all(text: str, fields: Any, p: dict[str, Any]) -> str | None:
    have = {x.strip() for x in re.split(r"[·,;]", text) if x.strip()}
    need = {x.strip() for x in re.split(r"[·,;]", value(fields, p["other"]) or "") if x.strip()}
    missing = sorted(need - have)
    return f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} on no pack record." if missing else None


def _is_number(text: str, _: Any, __: dict[str, Any]) -> str | None:
    """R2 format check: the value must be a valid number (units such as 'g' are not stripped here;
    the seed stores plain numbers, so a unit suffix is itself the error)."""
    return None if _num(text) is not None else f'"{text}" is not a number.'


def _required_if(text: str, fields: Any, p: dict[str, Any]) -> str | None:
    """R6 conditional: required when another field equals a given value.

    If the condition is met and *this* field is blank, return a message.  The standard engine
    calls this checker only when ``text`` is non-blank (a blank is a gap, not a finding), so
    this checker is used in the *inverse* direction: when the field IS filled and the condition
    field is NOT set to the trigger value, the value should be blank.  The more common direction
    (required when condition is met) is a gap, handled in B3b.  For now we use this only for
    the ``required_blank_unless`` pattern: if the condition is NOT met, the field should be
    blank (flag when filled and condition not met).

    Parameters in ``p``: ``when_field``, ``when_value``, ``blank_unless`` (bool, default False).
    When ``blank_unless`` is True: flag if the field has a value but the condition is NOT met.
    """
    when_val = value(fields, p["when_field"])
    if not when_val:
        return None
    condition_met = when_val == p["when_value"]
    if p.get("blank_unless") and not condition_met:
        return f'"{text}" should be blank when {p["when_field"].replace("_", " ")} is not {p["when_value"]}.'
    return None


def _fraction(text: str, _: Any, __: dict[str, Any]) -> str | None:
    """V123: a recycled-content value above 0 and below 1 is probably a fraction (e.g. 0.3 for
    30%), not a percentage.  Values of exactly 0 or ≥ 1 are fine."""
    n = _num(text)
    if n is None:
        return None
    return (
        f"{text} looks like a fraction rather than a percentage (multiply by 100 to get {_plain(n * 100)}%)."
        if 0 < n < 1
        else None
    )


CHECKS: dict[str, Checker] = {
    "digits": _digits,
    "gtin": _gtin,
    "integer": _integer,
    "range": _range,
    "list": _list,
    "flag": _flag,
    "adds_up": _adds_up,
    "not_above": _not_above,
    "near_evidence": _near_evidence,
    "contains_all": _contains_all,
    "is_number": _is_number,
    "required_if": _required_if,
    "fraction": _fraction,
}


def _evidence(fields: Any) -> dict[str, Any]:
    raw = value(fields, "x_evidence")
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _records(p: Any, market: str) -> dict[str, list[tuple[str, Any]]]:
    """The records of one product for a market: (record id, fields) by kind."""
    lines = [s for s in p.sales if (value(s.fields, "market") or "").upper() == market]
    # the product as seen from this market: with the GTINs its sales lines here carry
    gtins = " · ".join(value(s.fields, "gtins") for s in lines if value(s.fields, "gtins"))
    product = {**p.fields, "sales_gtins": {"value": gtins}} if gtins else p.fields
    return {
        "product": [(p.sku, product)],
        "component": [(c.code, c.fields) for c in p.components],
        "sales": [(f"{p.sku}-{market}-{(value(s.fields, 'period') or '')[:4]}", s.fields) for s in lines],
    }


def _sold_in(p: Any, market: str) -> bool:
    return any(
        (value(s.fields, "market") or "").upper() == market and (number(value(s.fields, "units_placed")) or 0) > 0
        for s in p.sales
    )


def _is_missing(fields: Any, field: str) -> bool:
    text = value(fields, field)
    return text == "" or text.upper() in {"N/A", "TBD", "-"}


def issues(
    products: list[Any], markets: list[str], *, states: dict[str, str] | None = None
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    cfg = _config()
    gap_rules = cfg.get("gaps", [])
    source_map = cfg.get("source_map", {})
    est_rules = cfg.get("estimates", {})
    states = states or {}
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for mk in markets:
        findings: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []
        suggestions: list[dict[str, Any]] = []
        dp_info = {d["id"]: d for d in reference()["data_points"]["dpMap"].get(mk, [])}
        runnable = [r for r in rules() if r["run"] and r["run"]["check"] in CHECKS and applies(r, mk)]
        mk_gaps = [g for g in gap_rules if g["dp"] in dp_info]
        for p in products:
            if not _sold_in(p, mk):
                continue
            recs = _records(p, mk)
            for g in mk_gaps:
                dp = dp_info[g["dp"]]
                src = source_map.get(dp.get("src", ""), {"owner": "Brand owner", "sys": "Company record"})
                for rid, fields in recs[g["on"]]:
                    if g.get("when_field") and value(fields, g["when_field"]) != g.get("when_value"):
                        continue
                    key = f"{rid}|{g['field']}"
                    if states.get(key) == "dismissed":
                        continue
                    if _is_missing(fields, g["field"]):
                        est_out = estimate_gap(
                            est_rules.get(g["field"], []),
                            g["field"],
                            g["on"],
                            SimpleNamespace(fields=fields),
                            p,
                            products,
                        )
                        gaps.append(
                            {
                                "key": key,
                                "sku": p.sku,
                                "rid": rid,
                                "field": g["field"],
                                "owner": src["owner"],
                                "sys": src["sys"],
                                "est": est_out["est"] if est_out else None,
                                "basis": est_out["basis"] if est_out else f"{dp['label']} missing",
                                "status": states.get(key, "open"),
                            }
                        )
            for r in runnable:
                run = r["run"]
                for rid, fields in recs[run["on"]]:
                    key = f"{rid}|{run['field']}"
                    if states.get(key) == "dismissed":
                        continue
                    text = value(fields, run["field"])
                    if text is None or str(text).strip() == "":
                        continue  # a missing value is a gap, not a finding
                    msg = CHECKS[run["check"]](str(text), fields, run)
                    if msg is None:
                        continue
                    findings.append(
                        {
                            "key": key,
                            "sev": r.get("sev", "error"),
                            "rule": r["id"],
                            "sku": p.sku,
                            "rid": rid,
                            "field": run["field"],
                            "value": str(text),
                            "msg": msg,
                            "fail": r.get("fail"),
                            "tags": r.get("tags", []),
                        }
                    )
                    ev = _evidence(fields).get(run["field"])
                    if ev:
                        suggestions.append(
                            {
                                "key": key,
                                "sku": p.sku,
                                "rid": rid,
                                "field": run["field"],
                                "from": str(text),
                                "to": str(ev["value"]),
                                "rule": r["id"],
                                "basis": ev.get("basis", ""),
                                "ref": ev.get("ref", ""),
                            }
                        )
        out[mk] = {"findings": findings, "gaps": gaps, "suggestions": suggestions}
    return out


def test_single_rule(rule: dict[str, Any], products: list[Any], markets: list[str]) -> list[dict[str, Any]]:
    """Dry-run a single validation rule on ``products`` across ``markets`` without saving."""
    run = rule.get("run")
    if not run or run.get("check") not in CHECKS:
        return []
    findings: list[dict[str, Any]] = []
    for mk in markets:
        if rule.get("dp") and not applies(rule, mk):
            continue
        for p in products:
            if not _sold_in(p, mk):
                continue
            recs = _records(p, mk)
            for rid, fields in recs.get(run["on"], []):
                text = value(fields, run["field"])
                if text is None or str(text).strip() == "":
                    continue
                msg = CHECKS[run["check"]](str(text), fields, run)
                if msg is None:
                    continue
                findings.append(
                    {
                        "market": mk,
                        "key": f"{rid}|{run['field']}",
                        "sev": rule.get("sev", "error"),
                        "rule": rule["id"],
                        "sku": p.sku,
                        "rid": rid,
                        "field": run["field"],
                        "value": str(text),
                        "msg": msg,
                    }
                )
    return findings


def validate_field(on: str, field: str, raw_value: str, fields: Any) -> str | None:
    """Run every runnable rule in the standard for (on, field); return the first error message or None."""
    text = str(raw_value).strip()
    if not text or text.upper() in {"N/A", "TBD", "-"}:
        return "Value cannot be blank or a placeholder."
    for r in rules():
        run = r["run"]
        if not run or run["on"] != on or run["field"] != field or run["check"] not in CHECKS:
            continue
        if r.get("fail") == "Warn":
            continue
        msg = CHECKS[run["check"]](text, fields, run)
        if msg is not None:
            return msg
    return None


def find_record(products: list[Any], rid: str) -> tuple[str, Any, Any] | None:
    """Locate a product, component, or sales line by its issue ``rid``."""
    for p in products:
        if p.sku == rid:
            return "product", p, p
        for c in p.components:
            if c.code == rid:
                return "component", p, c
        for s in p.sales:
            mk = (value(s.fields, "market") or "").upper()
            yr = (value(s.fields, "period") or "")[:4]
            if rid == f"{p.sku}-{mk}-{yr}":
                return "sales", p, s
    return None


def apply_value(products: list[Any], rid: str, field: str, raw_value: Any, *, source: str) -> tuple[str, Any, str]:
    """Write ``raw_value`` onto the matching record with ``source``; returns ``(on, product, old_value)``."""
    found = find_record(products, rid)
    if found is None:
        raise KeyError(rid)
    on, product, target = found
    old_val = value(target.fields, field)
    updates: dict[str, Any] = {field: raw_value}
    target.fields = set_values(target.fields, updates, source=source)
    if on == "component" and field == "weight_g" and source == "estimate":
        target.fields = set_values(target.fields, {"weight_source": "Estimated"}, source="estimate")
    return on, product, old_val


def approve_suggestion(products: list[Any], markets: list[str], key: str) -> str:
    """Apply a suggested correction from ``x_evidence`` by ``rid|field`` key; returns the applied value."""
    all_issues = issues(products, markets)
    for mk_data in all_issues.values():
        for sug in mk_data["suggestions"]:
            if sug["key"] == key:
                apply_value(products, sug["rid"], sug["field"], sug["to"], source="correction")
                return str(sug["to"])
    if "|" in key:
        rid, field = key.split("|", 1)
        found = find_record(products, rid)
        if found is not None:
            ev = _evidence(found[2].fields).get(field)
            if ev and "value" in ev:
                apply_value(products, rid, field, ev["value"], source="correction")
                return str(ev["value"])
    raise KeyError(key)
