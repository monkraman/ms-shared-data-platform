# Task P0-1: data points and field catalogue as database masters with admin APIs

Branch: `screen/03-masters-data-points` (already created). Read `AGENTS.md` first and follow its rules.

## Goal

Platform admins add and edit data points and fields through the API, with no deploy and no migration. Every engine (validation, gaps, import, products) uses the new values.

## What exists today (do not rebuild)

- `data_points` table (`app/catalog/models.py`, `DataPoint`), seeded once by migration 0005. Read-only API: `GET /admin/data-points` in `app/api/v1/data_points.py`.
- Field catalogue = `app/catalog/reference/fields.json`, read by `reference.fields()` in `app/catalog/reference.py` (sync, `@cache`). It is called from **sync code** in: `api/v1/gaps.py:160`, `api/v1/products.py:270,285`, `ingestion/service.py:45`, `quality/engine.py:37`, `quality/validation.py:137,179`.
- `reference.dictionary()` (data-points.json) is still read in `ingestion/sync.py:36` for a data point's source. Switch that to the table/cache too.
- Pattern to copy for admin CRUD: gap rules in `app/api/v1/gaps.py` (`RuleManager`, `PlatformDB`, `invalid_field`, `ProblemError`, `record_audit` with before/after).

## Steps

1. **Permission.** Add `PLATFORM_DATAPOINTS_MANAGE = "platform.datapoints.manage"` in `app/core/permissions.py` and give it to the platform admin role, the same way `PLATFORM_RULES_MANAGE` is given.

2. **Migration `0030_field_catalogue`** (`migrations/versions/20261201_0030_field_catalogue.py`, `down_revision = "0029_action_status_steps"`):
   - Table `fields`: `key` String(64) PK, `label` String(255), `dp` String(8) FK → `data_points.code` nullable, `level` String(32), `type` String(16), `allowed` Text nullable, `active` Boolean default true, `created_at`, `updated_at`.
   - Add `active` Boolean default true to `data_points`.
   - Seed `fields` from `app/catalog/reference/fields.json` (bulk insert, like 0005 does for data points). Also insert any data point from `data-points.json` that is missing in the table (on conflict do nothing).
   - Platform table: **no** `enable_tenant_rls()`. Grant read to the RLS role like 0005 does for `data_points` (copy its GRANT).
   - `downgrade()` drops the table and the column.

3. **Model.** `Field` in `app/catalog/models.py` (`Timestamps, Base`), and `active` on `DataPoint`. Export from `app/models.py`.

4. **Cache so sync callers keep working** (new `app/catalog/catalogue.py`):
   - Module-level `_fields: dict | None`, `_points: dict | None`, `_loaded_at: float`.
   - `async def refresh(db)`: load active fields and data points from the tables into the dicts.
   - `async def ensure_fresh()`: if not loaded or older than 60 s, open a platform session and `refresh`.
   - Change `reference.fields()` to return `_fields` when loaded, else the JSON file (keeps scripts and non-DB tests working). Remove `@cache` from it. Same idea for data points (`reference.data_point(code)`).
   - Call `ensure_fresh()` as a router dependency on the `/api/v1` router (`app/main.py` / `api_router`) and at the start of each job in `app/worker.py`.
   - After every admin write, `await refresh(db)` so the change shows at once in that process (other workers within 60 s; write that in SYSTEM_DESIGN).

5. **Endpoints** (in `app/api/v1/data_points.py`, tag "Data points", all `require_permission(Perm.PLATFORM_DATAPOINTS_MANAGE)` for writes):
   - `POST /admin/data-points` → 201. Code must match `^DP\d{2,3}$` and be new (409 if it exists). `source` in erp/supplier/plm/man, `outputs` from the known list, `countries` in `COUNTRY_CODES`.
   - `PATCH /admin/data-points/{code}` → name, description, source, system_field, outputs, countries, applies_from, active. 404 if missing. No DELETE: `active=false` retires it (rows in products still reference it).
   - `GET /admin/fields` (platform admin, with `?dp=&level=&active=` filters), `POST /admin/fields` → 201 (key `^[a-z][a-z0-9_]{1,63}$`, 409 if exists, `dp` must exist, `type` in Number/Code/Yes/No/Date/URL/List/Text/Email, `allowed` checked: a range `a–b` needs a<b).
   - `PATCH /admin/fields/{key}` → label, dp, level, type, allowed, active. Key cannot change.
   - Every write: `record_audit` with `action` `data_point.created|updated`, `field.created|updated`, before/after.
   - `GET /reference/fields` stays as it is (now served from the cache).
   - Each route: `response_model`, `summary`, and `responses={404:…, 409:…}` where they can happen.

6. **Tests** `tests/test_data_point_admin.py` (DB tests, copy fixtures from `tests/test_workspaces.py` or the gap rule tests):
   - platform admin creates a field → `GET /reference/fields` shows it; a product PATCH with that field validates by its type.
   - PATCH a field's `allowed` → `GET /validation` reports a value that is now invalid.
   - create data point → 201; same code again → 409; bad country → 422.
   - `active=false` field is gone from `/reference/fields`.
   - org admin → 403 on every write; no token → 401.
   - audit event written for each write.
   - Extend `tests/test_saas.py` if it checks shared data for client names.

7. **Generate the client and docs** (same commit):
   - `cd frontend && npm run api:generate`
   - Remove the two "Data points" lines from `docs/IMPROVEMENTS.md`.
   - Update `AGENTS.md` (client data section: fields are in the database), `docs/SYSTEM_DESIGN.md` (cache and 60 s rule), `docs/BACKEND_MASTERS_AND_API_PLAN.md` (mark rows 1–2 as done).

## How to check before asking for review

```bash
cd backend
alembic upgrade head && alembic downgrade -1 && alembic upgrade head
python -m pytest
ruff check . && ruff format --check .
```

Then in Swagger: create field `test_note` (Text) as platform admin, see it in `/reference/fields`, switch it off, see it gone.
