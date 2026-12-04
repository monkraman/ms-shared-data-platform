"""What the Traces client API serves: reference sections, workspace areas, saved stores and screens.

The names match the JSON that ``scripts/make_traces_data.mjs`` writes (``tests/test_client_api.py``
checks it), and the descriptions become the Swagger documentation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.permissions import Perm

REFERENCE_DIR = Path(__file__).resolve().parent / "reference"

# Platform-wide reference, the same for every workspace (frontend file in brackets).
REFERENCE: dict[str, str] = {
    "fees": "UK and Denmark fee tables, the rate table names and the fee years for the outlook "
    "(fees.js, feeOutlook.js, seed.js RATE_TABLE).",
    "rpd": "Defra's codes and columns for the UK RPD packaging data file (rpdRules.js).",
    "rules": "Validation standard (V codes on DP01–DP56 with their rule types), estimation, correction and "
    "fill steps (dpRules.js), and the main demo's estimation, validation and correction rules (seed.js).",
    "data_points": "Data points per market with their sources and outputs, the questions vendors are asked, "
    "the data point explorer map and field labels (dpCollect.js, dataPoints.js, dpSample.js dpLabels).",
    "horizon": "The stages a requirement goes through, the PPWR requirements and regime labels "
    "(seed.js STAGES, ppwrReqs, REGIME_LABEL). The requirements tracked for a client, with what they mean for "
    "its SKUs, are the workspace's (records: compliance).",
    "materials": "Materials a packaging part can switch to, by part kind and current material, with the "
    "typical weight ratio (materialSwitch.js).",
    "vendor_forms": "The vendor questions, form kinds, request cycle and reminders (dpRequests.js).",
    "organisation": "Data source groups and systems, where vendor answers are written back, "
    "and the setup lists: markets, regimes, producer roles, company sizes, access levels, data owners "
    "(dpOwners.js, dpSources.js, writeBack.js, setupDefaults.js).",
    "access": "Which screens each user type sees, view or edit, and what each power allows (access.js).",
    "flows": "The 'How it works' flowcharts shown from Setup (flows.js); {company} is filled in with the "
    "workspace's name.",
    "documents": "Pack types and the technical file reference used in the Declaration of Conformity (docData.js).",
}


@dataclass(frozen=True)
class Area:
    description: str
    write: str  # permission needed to save it


# A workspace's own records, stored per workspace (frontend file in brackets).
AREAS: dict[str, Area] = {
    "workspace": Area(
        "Reporting period, dataset version, legal entities, brand and labels, and the people named on "
        "screen (seed.js PERIOD, DATASET_VERSION, entities; tenant.js).",
        Perm.SETTINGS_MANAGE,
    ),
    "setup": Area(
        "Company, markets, regimes and team as Setup starts them (setupDefaults.js), and the client's "
        "departments with their contacts (dpOwners.js DEPTS); edits made in Setup are saved in the "
        "main store.",
        Perm.SETTINGS_MANAGE,
    ),
    "issues": Area("Data gaps and validation flags of the main screens (seed.js gaps, flags).", Perm.GAPS_RESOLVE),
    "compliance": Area(
        "Obligations, evidence, change history, the PPWR readiness matrix, last year's filings, and the "
        "upcoming requirements tracked for this client with the steps it needs (seed.js obligations, evidence, "
        "history, ppwrMatrix, horizon, horizonRules, LEAD; filingHistory.js).",
        Perm.ACTIONS_MANAGE,
    ),
    "insights": Area(
        "Recommendations with their evidence, the starting action items and the packaging changes "
        "already made (seed.js recs, recEvidence, startActions; feeHistory.js).",
        Perm.ACTIONS_MANAGE,
    ),
    "supply_chain": Area(
        "How each SKU is made (components → vendors → markets) and where each value came from "
        "(seed.js skuFlow, provenance).",
        Perm.PRODUCTS_MANAGE,
    ),
    "data_collection": Area(
        "Findings, gaps and suggested corrections of the data points pages, the source system "
        "connections and example values from this client's data (dpSample.js dpData; dpConnections.js; "
        "dataPoints.js dpExamples).",
        Perm.PRODUCTS_MANAGE,
    ),
}

# What the frontend saved in the browser until now; each is one store, saved whole.
STATE: dict[str, str] = {
    "main": "Main screens: markets, currency, setup, gaps, flags, lock, DoCs, actions (state/DemoContext.jsx).",
    "data-points": "Data points pages: estimates used, vendor requests and answers, confirmations, sync log, "
    "data source answers (state/dpState.js).",
    "vendor-portal": "Supplier portal: which vendor it is shown as, which vendors registered (state/vendorPortal.js).",
    "scenarios": "Saved scenarios (scenarios/scenarioApp.js).",
    "scenario-assumptions": "Scenario assumptions (scenarios/scenarioApp.js).",
}
# The browser storage keys the stores had first. The API still accepts them, and each store's data stays
# under its first name in ``client_records`` (``state:<first name>``), so no data moves.
FIRST_NAMES: dict[str, str] = {
    "main": "khc-demo-state-v3",
    "data-points": "dp-pages-v2",
    "vendor-portal": "khc-vendor-portal-v1",
    "scenarios": "kh-scenario-modelling-v7",
    "scenario-assumptions": "kh-scenario-assumptions-v1",
}
LEGACY_STORES: dict[str, str] = {v: k for k, v in FIRST_NAMES.items()}


def store_name(store: str) -> str:
    """The store's name, for its name or its first (browser) name."""
    return LEGACY_STORES.get(store, store)


STATE_WRITE = Perm.PRODUCTS_MANAGE

SCREEN_TITLES: dict[str, str] = {
    "shell": "App shell (menu, top bar, notifications)",
    "home": "Home",
    "setup": "Setup",
    "change-log": "Change log",
    "component-library": "Component library",
    "data-collection": "Data collection",
    "data-gaps": "Data gaps",
    "data-validation": "Data validation",
    "sku-library": "SKU library",
    "product-passport": "Product passport",
    "compliance": "Compliance",
    "hotspots-scenarios": "Hotspots & scenarios",
    "horizon": "Horizon scanning",
    "compliance-risk": "Compliance risk",
    "actions": "Actions",
    "vendor-portal-app": "Supplier portal",
    "vendor-form": "Vendor form (link)",
    "client-sources-form": "Client data sources form (link)",
    "vendor-onboarding": "Vendor onboarding (link)",
    "vendor-portal-demo": "Vendor portal (demo)",
    "vendor-document-upload": "Vendor document upload (demo)",
    "vendor-correction": "Vendor correction (demo)",
}


@lru_cache
def reference() -> dict[str, Any]:
    return json.loads((REFERENCE_DIR / "traces.json").read_text(encoding="utf-8"))


@lru_cache
def screens() -> dict[str, dict[str, Any]]:
    return json.loads((REFERENCE_DIR / "screens.json").read_text(encoding="utf-8"))
