# Traces: what the client was shown, and what the backend does

The Traces frontend (`EPR-PPWR-KHC-frontend-main`, 27 screens) is what Kraft Heinz has seen. Today it computes
everything in the browser (`utils/calc.js`, `dpModel.js`, `ratingRules.js`, `hotspotRule.js`, `feeDrill.js`,
`rpdRules.js`, `docData.js`) and keeps every change in local storage. This file lists each feature it shows,
whether the backend can do it for real, and what is left. Read with [TRACES_CLIENT_API_STATUS.md](TRACES_CLIENT_API_STATUS.md).

Sources: the frontend's screens, `src/state`, `src/utils`, `src/data/access.js` (powers per user type),
`docs/feedback-plan-24nov.md` and `docs/team-tasks-24nov-*.md`. Checked 30 Nov 2026.

**Status:** ✅ real in the backend · ◐ the platform has an engine but Traces does not use it, or it does part ·
🗄 stored only (`/client/records` or `/client/state`, no logic) · ❌ nothing in the backend

## 1. Sign-in, people and access

| Feature (where in Traces) | Status | What is left |
| --- | --- | --- |
| Sign in, refresh, sign out, idle sign-out (Sign in) | ✅ | |
| Four user types: Super admin, Admin, Manager, Viewer (`access.js`) | ✅ | Roles org_admin, admin (new), analyst, viewer; consultants work as Admins. `GET /client/access` gives the type. Traces still has to read it |
| Powers per user type: sign DoCs, lock and approve fee, submit filings, write back, accept estimates, send forms, model scenarios, download, manage connections, add admins (`POWERS`) | ✅ | Twelve permissions, enforced on today's endpoints and on store saves. Downloads are still built in the browser, so `download` and `doc-download` are enforced once files come from the backend |
| Team in Setup: invite, access level, countries, data groups owned (Setup › Team) | ◐ | `/users/team` adds members with a temporary password. Missing: countries per person, data owner groups, invite email |
| Department users ("Data owner": Sales, Master data, Packaging, Finance, Compliance) who see only their tasks | ❌ | Department on the membership, tasks routed by `deptOf` |
| Vendor login: register from an invite, own portal, sees only its components (Vendor portal) | ❌ | Vendor user type tied to a partner, invite and register, RLS by vendor |
| "View as" a user type, a vendor or a department | ❌ | Audited impersonation (read only) |
| Change log of every action, export as CSV (Change log) | ◐ | `audit_events` records backend changes. Missing: a workspace audit list endpoint; actions done only in the browser are not recorded |
| Notifications and nudges (bell) | ❌ | Notifications table and endpoint; daily digest (G4: no email chasing) |

## 2. Setup

| Feature | Status | What is left |
| --- | --- | --- |
| Company, legal entities, markets, regimes, producer role, size (Setup) | 🗄 | Saved as a store. Should go to the workspace and legal entities the platform already has |
| Data sources form per data point, sign-off per group, sent as a link (Setup › Data sources) | 🗄 | Store only. Needs token links and applying answers to the data map |
| Vendor onboarding: add a vendor, its countries and factories, onboarding form, approve (Setup › Vendor onboarding) | ◐ | Partners table exists; no endpoint to add or approve a partner |
| Connections Snowflake and Trace One, daily sync (Setup, Data sources) | ◐ | Platform has simulated SAP and Trace One syncs; Traces shows Snowflake. Real connectors not built |
| Rules and upcoming updates (Setup › Rules) | ◐ | Reference only. Platform gap rules exist but are not the Traces V-codes |

## 3. Data: collection, gaps, validation

| Feature | Status | What is left |
| --- | --- | --- |
| SKUs, components, vendors, factories (SKU library, Component and Vendor library) | ✅ | `/client/catalogue` from products and partners |
| Edit a value with its history (SKU page) | ◐ | `PATCH /products` exists; Traces does not call it |
| Data gaps per market, estimable or not, owner, fee at stake (Data gaps) | ◐ | Platform gap engine runs on the same products, but the Traces gaps come from stored records. Map Traces' fields and rules to the engine |
| Apply estimates, in bulk (Data gaps) | ◐ | `POST /gaps/estimate` exists; Traces uses its own |
| Request data from a vendor or owner, reminders every 7 days, withdraw (Data gaps, Vendor requests) | ❌ | Requests table, due dates, reminder job |
| Validation V01–V119 with suggested corrections, compliance impact, fee impact (Data validation) | ◐ | Platform validation runs on the field catalogue; the Traces standard (`dpRules.js`, 119 rules) is not in it |
| Approve or dismiss corrections (Data validation) | ◐ | `POST /validation/apply` exists |
| Write back to SAP and Trace One: export file per system, "Sync now", still-old status (Data validation, Data sources) | ❌ | Send-back queue, file per system, check on next sync (feedback plan R1–R7) |
| Vendor form by link: answer, attach file, confirm values (vendor form) | ❌ | Token links, answers saved, review by a manager |
| Read values from an uploaded document ("6 of 7 values found") (Vendor upload) | ❌ | File storage, then extraction (Gemini key in the backend) |
| Dataset version and lock (Compliance) | ❌ | Snapshot of the data at lock, version number |

## 4. Compliance

| Feature | Status | What is left |
| --- | --- | --- |
| UK EPR fee, base fees YEAR1 and YEAR2, household only, RAM modulation | ✅ | `/client/fees` and `/client/ratings` give Traces' numbers (tested). Traces still calls `calc()`; the platform's own EPR screen still uses its older engine |
| Denmark EPR fee with Green/Yellow/Red modulation | ✅ | In the registry with Traces' rates, status *indicative*: check against the official tariff before filing |
| Readiness matrix per SKU and regime (Compliance) | 🗄 | Stored `ppwrMatrix`; derive from gaps and findings |
| Obligations, deadlines, calendar, own reminders, .ics download (Compliance, Calendar) | 🗄 | Stored; reminders in a store. Obligations need a table with dates per workspace |
| UK RPD file (Defra columns and checks), export CSV, kept in evidence (Compliance › UK EPR) | ❌ | Port `rpdRules.js` to the backend; store each export |
| Denmark report CSV | ❌ | Same |
| Submit a filing, filed periods, receipt and invoice (Compliance, Compliance risk) | 🗄 | Stored `filingHistory`. Needs filings table and the `submit` power |
| PPWR Declaration of Conformity, Danish and English (DoC tools) | ◐ | Platform builds it (`ppwr_doc.py`); Traces builds its own (`docData.js`) |
| Sign and issue DoCs, signature settings, signer per DoC | ❌ | Signatures, issued versions frozen, audit |
| DoC as PDF and Word, ZIP of signed DoCs | ❌ | Built in the browser; backend should keep the issued file |
| Email a DoC to a requester, DoC requests and sharing log | ❌ | Email service, requests table |
| Evidence and technical file library | ❌ | File storage |
| Product passport, publish (Product passport) | ❌ | DPP module, public page |

## 5. Insights

| Feature | Status | What is left |
| --- | --- | --- |
| Hotspots: 75% of the fee, intensity 1.5×, by market, SKU, vendor, plant, component (Hotspots) | ◐ | Platform hotspots use a different rule. Port `hotspotRule.js` and `feeDrill.js` records |
| Recommendations with evidence (Insights) | 🗄 | Stored `recs`. Platform has rule-based recommendations |
| Scenarios: switch material, move vendor, lighter, rating step up, take out; growth, UK uplift, pack cost; saved (Scenarios) | ◐ | Platform scenario takes weight and material overrides, not saved. Missing: the other measures and saving |
| Future fee years (feeOutlook) | 🗄 | Reference only |
| Horizon: rules, stages, lead times, PPWR requirements (Horizon) | ◐ | Platform horizon milestones and lead time exist; Traces content is reference |
| Compliance risk 2027 (Compliance risk) | ❌ | Risks are typed in the screen |
| Action tracker: owner, due, steps, nudges, shelve (Actions) | ◐ | Platform action items have owner, due, status. Missing: steps history, nudges, shelve; Traces keeps them in a store |
| Currency GBP / EUR / USD | ❌ | Frontend only, fixed rates of 11 Nov 2026 |

## Built to scale: more countries, rules, data and tools

Kraft Heinz is shown two countries (UK, DK) and three regimes. More countries, regulations, data points and
source systems will follow, for this client and others. The rule: **a new country, regime, rate, rule or data
point is data, added without code; new code is needed only for a new kind of calculation or a new tool.**

| Part | Today | What makes it scale |
| --- | --- | --- |
| Regimes and rates | `app/modules/reference/regimes.json`: one entry per regime with country, channels, rates by material, modulation. A new country is an entry, but needs a deploy, and rates have no dates | Regimes and rates in tables, each rate with `valid_from` and `valid_to` and its source, so 2026 and 2027 rates live side by side and a filing uses the rates of its period. Platform admins edit them |
| Fee calculation | One engine (`epr.py`): weight × rate, by material and channel, modulated by a rating | A calculator per *kind* of regime (weight × rate, eco-modulated, per unit, ...), chosen by the regime's `kind`. A country of an existing kind needs no code |
| Ratings (UK RAM, DK Green/Yellow/Red, PPWR A–E) | Rules in `assessment.json` | Rating scales per regime as data; the rule set versioned with dates |
| Data points | `data_points` table with `applies_from` and markets | Already data. A new country adds which data points it needs |
| Gap and validation rules | `gap_rules` table with modules and countries; validation from the field catalogue | Traces' V-codes into the same table, with regime, country and dates; per-client overrides |
| Obligations and deadlines | Typed in Traces data files | Table per regime (what is filed, when, to whom); each workspace's obligations follow its countries |
| Source systems | Simulated SAP and Trace One syncs share one import pipeline | A connector interface: each system (Snowflake, SAP, Trace One, Excel, a supplier portal) maps its columns to data points; a new tool is one connector |
| A client's scope | Workspace countries and modules | Already per workspace; screens show what it has |
| Traces frontend | UK and DK written into about 35 files (`calc.js`, `MKS`, `ALL_MARKETS`, `feeDrill.js`, `hotspotRule.js`, ...) | Traces reads markets, regimes and rates from the API. Needs the Traces team; list the files for them when step 2 is done |

## Build order (proposed)

Each step makes a screen real without changing how it looks.

1. **Powers and roles** in the backend (one list, enforced on every write). Done 30 Nov 2026.
   Step 2's backend (registry, ratings, `/client/fees`) done 30 Nov 2026; Traces still has to call it.
2. **Regime registry and one fee engine**: regimes and dated rates in tables, a calculator per kind, UK and DK
   rates and ratings from Traces checked against their sources; `GET /client/fees` returns what `calc()` returns
   for any number of markets. Then Home, SKU library, Hotspots and Scenarios read it.
3. **Gaps and validation from the engines**: Traces V-codes into the rule library; `records.issues` computed.
4. **Requests, reminders and notifications** (vendors and departments answer in the tool).
5. **Token links and vendor login** for vendor forms, onboarding and the data sources form.
6. **Filings**: lock and version the dataset, RPD and DK files, submit, evidence library with file storage.
7. **DoCs**: sign, issue, keep the file, requests and sharing, email.
8. **Write-back** files per system and the still-old check.
9. Passport publish, document reading, real Snowflake and Trace One connectors.
