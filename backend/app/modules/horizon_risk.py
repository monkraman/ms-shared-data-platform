"""Horizon requirements readiness and compliance risk computation from real DB data."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from app.modules import horizon as horizon_mod
from app.modules.models import ComplianceRisk, HorizonLeadClass, HorizonRequirement


def _today(on: date | None = None) -> date:
    return on or datetime.now(UTC).date()


def compute_horizon(
    requirements: list[HorizonRequirement],
    lead_classes: list[HorizonLeadClass],
    issues: list[dict[str, Any]],
    *,
    lead_months: int = 3,
    on: date | None = None,
) -> dict[str, Any]:
    """Compute horizon requirement readiness from open issues and lead-time step dates."""
    today = _today(on)
    lead_by_id = {lc.id: lc for lc in sorted(lead_classes, key=lambda x: x.sort_order)}
    open_issues = [i for i in issues if i.get("status", "open") in ("open", "requested")]

    items: list[dict[str, Any]] = []
    for req in requirements:
        applies = req.applies_on
        phase = horizon_mod.phase(applies, lead_months, today)
        collect_from = horizon_mod.collect_from(applies, lead_months) if applies else None

        affected_skus = set(req.affects or [])
        relevant_issues = [i for i in open_issues if not affected_skus or i.get("sku") in affected_skus]
        # Readiness: 100% when no open issues affect the requirement's SKUs; otherwise scaled down per open issue.
        if not relevant_issues:
            ready_pct = 100
        else:
            denom = max(len(relevant_issues) + len(affected_skus) * 2, 1)
            ready_pct = max(0, round(100 * (1 - len(relevant_issues) / denom)))

        steps: list[dict[str, Any]] = []
        for lc_id in req.needs or []:
            lc = lead_by_id.get(lc_id)
            if lc is None:
                continue
            start_by = horizon_mod.collect_from(applies, lc.months) if applies else None
            steps.append(
                {
                    "id": lc.id,
                    "label": lc.label,
                    "months": lc.months,
                    "owner": lc.owner,
                    "start_by": start_by.isoformat() if start_by else None,
                    "due_now": bool(start_by and start_by <= today),
                    "done_when": lc.done_when,
                }
            )

        items.append(
            {
                "id": req.code,
                "regime": req.regime,
                "title": req.title,
                "stage": req.stage,
                "date": req.date_label or (applies.isoformat() if applies else ""),
                "applies_on": applies.isoformat() if applies else None,
                "collect_from": collect_from.isoformat() if collect_from else None,
                "phase": phase,
                "ready": ready_pct,
                "open_issues": len(relevant_issues),
                "needs": list(req.needs or []),
                "steps": steps,
                "dps": list(req.dps or []),
                "affects": list(req.affects or []),
                "summary": req.summary,
                "source": req.source,
                "means": list(req.means or []),
                "outlook": dict(req.outlook or {}),
            }
        )

    return {
        "as_of": today.isoformat(),
        "lead_months": lead_months,
        "lead_classes": [
            {
                "id": lc.id,
                "label": lc.label,
                "months": lc.months,
                "owner": lc.owner,
                "client_action": lc.client_action,
                "tool_action": lc.tool_action,
                "done_when": lc.done_when,
                "why": lc.why,
                "color": lc.color,
            }
            for lc in sorted(lead_classes, key=lambda x: x.sort_order)
        ],
        "requirements": items,
    }


def compute_risk(
    obligations: list[dict[str, Any]],
    filings: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    risks: list[ComplianceRisk],
    *,
    on: date | None = None,
) -> dict[str, Any]:
    """Compute compliance risk view from workspace obligations, filings, open issues, and risks."""
    today = _today(on)
    open_by_id = {i["id"]: i for i in issues if i.get("status", "open") in ("open", "requested") and i.get("id")}
    filings_by_ob = {f["obligation_id"]: f for f in filings if f.get("obligation_id")}
    risks_by_ob = {r.obligation_code: r for r in risks}

    rows: list[dict[str, Any]] = []
    for ob in obligations:
        if ob.get("kind") not in ("filing", "review"):
            continue
        due_str = ob.get("date")
        if not due_str:
            continue
        due_date = date.fromisoformat(due_str)
        to_due = (due_date - today).days
        if to_due < -60:
            continue

        matched_issues = [open_by_id[nid] for nid in (ob.get("needs") or []) if nid in open_by_id]
        risk = risks_by_ob.get(ob["id"])
        filing = filings_by_ob.get(ob["id"])
        soon = to_due <= 90

        if ob.get("pct", 0) >= 100 or (filing and filing.get("status") == "submitted"):
            stand = "ready"
        elif to_due < 0:
            stand = "overdue"
        elif soon and (ob.get("tone") == "red" or any(i.get("level") == "blocked" for i in matched_issues)):
            stand = "blocked"
        elif (soon and matched_issues) or (risk and risk.level == "now"):
            stand = "held"
        elif soon:
            stand = "track"
        else:
            stand = "later"

        rows.append(
            {
                "id": ob["id"],
                "kind": ob.get("kind"),
                "regime": ob.get("regime"),
                "title": ob.get("title"),
                "date": due_str,
                "to_due": to_due,
                "owner": ob.get("owner"),
                "pct": ob.get("pct", 0),
                "stand": stand,
                "issues": [
                    {"id": i["id"], "title": i.get("title", ""), "level": i.get("level")} for i in matched_issues
                ],
                "filing": filing,
                "risk": (
                    {
                        "id": risk.code,
                        "level": risk.level,
                        "certainty": risk.certainty,
                        "if": risk.impact_if_ignored,
                        "why": risk.why,
                        "packs": risk.packs,
                        "do": risk.action_text,
                        "owner": risk.owner,
                        "due": risk.due_date.isoformat() if risk.due_date else None,
                        "to": risk.link_to,
                    }
                    if risk
                    else None
                ),
            }
        )

    rows.sort(key=lambda r: r["date"])
    return {
        "as_of": today.isoformat(),
        "groups": {
            "now": [r for r in rows if r["stand"] in ("overdue", "blocked", "held", "start")],
            "next": [r for r in rows if r["stand"] in ("track", "later")],
            "done": [r for r in rows if r["stand"] == "ready"],
        },
        "rows": rows,
    }
