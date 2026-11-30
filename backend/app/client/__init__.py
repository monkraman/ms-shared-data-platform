"""Data for the Traces client frontend, in the shapes its screens read.

- ``reference/traces.json``: platform-wide reference (fee tables, rules, data point map, ...).
- ``reference/screens.json``: which reference sections, workspace areas and saved stores each screen reads.
- ``ClientRecord`` (table ``client_records``, tenant RLS): a workspace's own records per area, and the
  stores the frontend saves its edits to (until now kept in the browser's local storage).

All of it is built by ``scripts/make_traces_data.mjs`` from the frontend's own data files, so the API
returns exactly what the screens show today. The SKUs, components, vendors and factories are stored as
products and partners instead (``GET /client/catalogue``).
"""
