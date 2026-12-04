# Backend: masters, API test order and what is left

Status on 1 Dec 2026 (branch `fix/migrations-0027-0028`). Use this page to test every API in order, to show the team how the backend fits together, and to pick up the remaining backend work.

## 1. Where the configuration lives today

Configuration is mixed. Some of it is in the database and has an API. Some is in the database, seeded once, with no API to change it. The rest is JSON files in the code, so changing it needs a deploy.

| Master (platform data) | Stored in | Read API | Write API | Change today needs |
| --- | --- | --- | --- | --- |
| Data points (DP01…) | `data_points` table, seeded by migration 0005 from `seeds/data_points_seed.json` | `GET /admin/data-points` | none | a migration |
| Field catalogue (label, type, allowed values, range) | `app/catalog/reference/fields.json` | `GET /reference/fields` | none | a deploy |
| Field validation (type checks, "Did you mean") | code: `app/quality/validation.py`, rules read from `fields.json` | through `/validation` | none | a deploy |
| Validation standard (V codes) | text in `app/client/reference/traces.json`, parameters in `app/quality/reference/standard_params.json`, one checker per rule type in `app/quality/standard.py` | `GET /client/standard` | none | a deploy |
| Gap rules | `gap_rules` table | `GET /admin/gap-rules` | `POST`, `PATCH /admin/gap-rules/{id}` | nothing (already a master) |
| Regimes, rate sets, FX | `regimes`, `regime_rate_sets`, `fx_rates` tables, loaded by `python -m app.seed regimes` from `seeds/regimes/regimes.json` | `GET /client/regimes`, `/compliance/regimes` | none | a re-seed |
| RAM / PPWR assessment rules | `app/modules/reference/assessment.json`, `app/modules/ratings/` | through `/products`, `/client/ratings` | none | a deploy |
| Obligations (filing calendar) | `obligations` table from `seeds/regimes/obligations.json` | `GET /client/obligations` | none | a re-seed |
| Horizon milestones | `app/modules/reference/horizon.json`; lead classes in `horizon_lead_classes` from `seeds/regimes/horizon_lead.json` | `GET /horizon`, `/client/horizon` | lead months only (`PUT /horizon/settings`) | a deploy / re-seed |
| Countries, modules | code: `app/platform/reference.py` | `GET /reference/countries`, `/reference/modules` | none | a deploy |
| Powers (who may do what) | code: `app/client/powers.py`, `app/core/permissions.py` | `GET /client/access` | none | a deploy |

Rule of thumb for what moves into the database:

- **Database master with an admin API:** anything Monk Spaces edits as regulations change: data points, field catalogue, validation rules, regimes and rates, FX, obligations, horizon milestones, assessment thresholds.
- **Stays in code:** the *kinds* of check (number range, allowed list, GTIN check digit, required-if) and the fee calculators. A new rule is data; a new rule *kind* is code. That is how `standard.py` already works, so keep that design and only move the rule rows into tables.

## 2. API test order (today)

Swagger is at `/docs`. Sign in once, copy `access_token`, press Authorize. Steps 1–3 need the platform admin; from step 4 switch into the client workspace (`POST /auth/switch-tenant`) or sign in as the org admin.

| # | Group | Endpoints | Who |
| --- | --- | --- | --- |
| 0 | Health | `GET /health`, `/health/ready` | anyone |
| 1 | Sign-in and session | `POST /auth/sign-in`, `GET /auth/me`, `POST /auth/refresh`, `/auth/switch-tenant`, `/auth/sign-out` | all |
| 2 | Platform masters | `GET /reference/countries`, `/reference/modules`, `/admin/data-points`, `/reference/fields`, `GET/POST/PATCH /admin/gap-rules` | platform admin |
| 3 | Workspaces and users | `GET/POST/PATCH /admin/tenants`, `GET/POST/PATCH /admin/users`, `PUT …/memberships`, `POST …/password` | platform admin |
| 4 | Workspace setup | `GET/PUT /client/setup`, `GET/POST/PATCH/DELETE /team`, `GET /client/access` | org admin |
| 5 | Data in | `GET/POST /data-sources`, `POST /data-sources/{id}/sync`, `POST /imports` → `PUT …/mapping` → approve, `GET /imports`, `GET /jobs/{id}` | org admin |
| 6 | Products | `GET /products`, `GET/PATCH /products/{sku}`, components, `GET …/history`, `GET /client/catalogue` | analyst |
| 7 | Data quality | `GET /validation`, `POST /validation/apply`, `GET /gaps`, `POST /gaps/{id}/resolve`, `POST /gaps/estimate`, `GET /data-overview`, `GET /client/issues` and its accept / request / approve / dismiss / value actions | analyst |
| 8 | Requests and notifications | `GET/POST /client/requests`, withdraw, `GET /client/notifications`, mark read | analyst |
| 9 | Compliance | `GET /compliance/regimes`, `/compliance/epr/{regime}`, `/compliance/ppwr/declarations`, `GET/POST /client/fees`, `/client/ratings` | analyst |
| 10 | Dataset, reports, filings | `GET /client/dataset`, lock / unlock, `GET /client/reports`, `/client/reports/uk-rpd`, `/client/reports/dk-report`, `GET /client/filings`, submit | admin (powers) |
| 11 | Declarations (DoC) | `GET /client/docs`, sign, file, share, shares | admin (`docs.sign`) |
| 12 | Insights | `GET /client/hotspots`, `/modules/epr/{regime}/insights`, scenario, `GET/POST/DELETE /client/scenarios`, `GET/POST/PATCH /client/actions` and step / nudge / shelve | analyst |
| 13 | Horizon and risk | `GET /horizon`, `PUT /horizon/settings`, `GET /client/horizon`, `/client/risk`, `/client/obligations`, `/client/calendar.ics`, reminders | analyst |
| 14 | Files, write-back, audit | `GET/POST/DELETE /client/files`, `/client/evidence`, `GET /client/writeback`, export, `GET /client/change-log`, export | admin |
| 15 | Home | `GET /home`, `GET /client/screens/{screen}` | everyone |

Negative tests to show the team for each group: no token → 401; a role without the permission → 403; workspace A's token cannot read workspace B (RLS); a module switched off → 403.

## 3. What is left to build (backend), in order

### P0 – masters Monk Spaces manages (platform admin APIs)

All under `/admin/...`, `require_permission(Perm.PLATFORM_…_MANAGE)`, audited, platform tables (no tenant RLS), with an `effective_from` / `version` so past filings keep the values they used.

1. **Data points:** ✅ `POST`, `PATCH /admin/data-points/{code}`, retire instead of delete (`active` flag, migration `0030_field_catalogue`).
2. **Field catalogue in the database:** ✅ `fields` table (`key`, `label`, `dp`, `level`, `type`, `allowed`, `active`, migration `0030_field_catalogue`), `GET/POST/PATCH /admin/fields`. `app/catalog/catalogue.py` caches active fields & data points (refreshed on write, 60 s TTL across workers); `fields.json` is the seed/fallback.
3. **Validation rules in the database:** ✅ `validation_rules` table (`0031_validation_rules`, seeded from `standard_params.json` + `traces.json`), `GET/POST/PATCH /admin/validation-rules`, and `POST /admin/validation-rules/{code}/test` (dry-run on a workspace without saving). `app/quality/standard.py` caches active rules (refreshed on write, 60 s TTL across workers). Kinds stay in code (`CHECKS`).
4. **Regimes, rate sets, FX:** ✅ `GET/POST /admin/regimes`, `PATCH /admin/regimes/{id}` (name, currency, source, order), `POST /admin/regimes/{id}/rate-sets` (a new period; the open one before it is closed on its start date, nothing else is ever edited; an overlapping start is 409), `GET/POST /admin/fx-rates` (units per EUR for a date; every regime currency required). Permission `platform.regimes.manage`. Home, products, insights and scenarios now read the stored registry (`registry.load_or_default`), so an admin change shows everywhere. `tests/test_regimes_admin.py`.
5. **Obligations and horizon milestones:** ✅ `GET/POST /admin/obligations`, `PATCH /admin/obligations/{id}`; `GET/POST /admin/horizon-milestones`, `PATCH /admin/horizon-milestones/{id}` (turn off instead of delete). Milestones moved from `horizon.json` into `horizon_milestones` (migration `0032_horizon_milestones`, seeded from that file, which stays as the fallback); the Horizon screen reads the table. Permission `platform.regimes.manage`. `tests/test_horizon_admin.py`.
6. **Assessment thresholds (RAM, PPWR grades, 2030 targets):** ✅ `GET /admin/assessment-rules`, `PUT /admin/assessment-rules/{section}` (a section is saved whole, with the same keys the engine reads; percentages checked, grades A–E descending). Stored in `assessment_rules` (migration `0033_assessment_rules`, seeded from `assessment.json`, which stays as the fallback) and cached by `app/modules/assessment_rules.py` (60 s TTL, refreshed on write). Permission `platform.rules.manage`. `tests/test_assessment_admin.py`.
7. **Countries and modules:** small tables + `/admin/countries`, `/admin/modules` only if a new country or module must come without a deploy; otherwise leave in code.

### P1 – clean-up so the API is easy to test and document

- **Two APIs for the same thing.** `/actions` (insights.py) and `/client/actions`; `/validation` + `/gaps` and `/client/issues`; `/modules/epr/{regime}/scenario` and `/client/scenarios`. Pick one per feature (the `/client/*` ones are what the Traces frontend uses), mark the other `deprecated=True` in the route so Swagger shows it, and remove it after the frontend moves.
- **`client.py` is 1,738 lines.** Split into routers by area (`client/issues.py`, `client/docs.py`, `client/filings.py`, …) under the same `/client` prefix. No URL changes.
- **Every route has** `response_model`, `summary`, `tags`, example bodies (`json_schema_extra`), and the error responses it can return (401, 403, 404, 409, 422).
- **Lists** take `limit`/`offset` (or a cursor) and return the total; filters as query parameters.
- **One error shape** everywhere (`app/core/errors.py`): `{"code", "message", "details"}`.
- **Idempotency** on actions that send or submit (`filings/{id}/submit`, `docs/{sku}/share`, nudges): accept an `Idempotency-Key` header.
- **Postman / Bruno collection** in `backend/api-tests/` following the order in section 2, with an environment file per stage (local, staging) and no passwords in it.

### P2 – postponed items still open

From [IMPROVEMENTS.md](IMPROVEMENTS.md): failed import marks its batch failed, scheduled syncs, invitation and password-reset email, users change their own password, sales-line editing, undo an import, stored gaps for large workspaces, real Denmark and SB 54 rates, DPP and LCA modules.

## 4. Definition of done for each new API

1. Agreed shape first (rule 3), route with `require_permission`, Pydantic in and out.
2. Migration with `enable_tenant_rls()` for tenant tables; platform tables have none.
3. Audit event for every write.
4. Tests: happy path, 401, 403, other workspace, validation error. `tests/test_saas.py` extended when the API is shared.
5. `npm run api:generate` so the typed frontend client matches.
6. Docs in the same change: `AGENTS.md`, `docs/SYSTEM_DESIGN.md`, this page, `IMPROVEMENTS.md` (delete the line it closes).
