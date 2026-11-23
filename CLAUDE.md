# Al-Jumira HMS: standing rules

Read `AGENTS.md` first (how to navigate and edit this repo) and `docs/PROJECT_MAP.md` for
where each feature lives. This file records the product decisions every session must follow.

## Goal and working method

Turn the system into a production Hospital Management System for a Bangladeshi hospital,
keeping the existing colours. Roadmap approved 2026-11-23 (2FA is **not** wanted):

| Phase | Scope | DB changes |
| --- | --- | --- |
| 0 Foundations | tokens, shared components, deny-by-default permissions, idle sign-out, per-account login limit, backup guide | none |
| 1 Security core | role presets, audit log v2 (incl. record views), soft delete/archive, indexes, staff password reset | additive |
| 2 Patient & EMR | NID, photo, duplicate check, allergies, ICD-10 diagnoses, vitals, timeline, documents | yes |
| 3 Billing | Decimal money, unified invoices/payments/refunds, packages, insurance/corporate, tax | yes (careful, stepwise) |
| 4 Pharmacy & inventory | catalogue link, expiry, stock balances, alerts, dispense from prescription, POs | yes |
| 5 Lab & radiology | age/sex ranges, abnormal flags, sample tracking, radiology orders/reports/files | yes |
| 6 IPD/nursing/ER/OT | transfers, discharge summary, MAR, vitals chart, handover, triage, OT | yes |
| 7 HR/notifications/settings | roster, attendance, notification centre, pluggable SMS/WhatsApp, hospital profile | yes |
| 8 Experience & reports | grouped sidebar, Ctrl+K, dark mode, shared tables everywhere, exports, role dashboards, Bangla | small |

- One module at a time. Never break existing features; never delete existing data.
- **Before any migration:** show the user the migration plan (tables/columns, backfill,
  rollback) and wait for approval. Additive changes first; never drop or rewrite data.
- After every step: run `manage.py check`, the relevant tests and `node --check` on changed JS,
  screenshot changed UI, then summarise what changed and how to test it.
- Tests: `USE_SQLITE=1 .venv/Scripts/python.exe manage.py test hospital care`. 7 known
  environment-only errors (2 `care.test_imports`, 5 Care schedule tests) are the baseline.
- Git: the user runs `git add`, `git commit` and `git push` themselves. Never stage, commit or
  push on your own initiative, and never open PRs. Push **only when the user says to push**: then
  push the current branch (`git push`, never `--force`, not `main` unless they name it), after
  checking the unpushed commits for secrets, databases and temp artifacts.

## Design tokens (keep the existing colours)

`static/css/tokens.css` is the only place colours, spacing, radius, type and shadows are
defined. New CSS uses `var(--hms-*)` only: no raw hex values.

- Brand: primary red `--hms-red-500 #e30935` (hover `#cb0005`, active `#a80109`),
  ink navy `--hms-navy-900 #07135a`, heading navy `#10386f`, accent indigo `#2e3192`,
  link blue `#1d59ac`, page `#f5f9ff`, surface `#ffffff`, border `#e9eef8`, muted `#6778ab`.
- Use semantic tokens in components (`--hms-color-primary`, `-text`, `-muted`, `-surface`,
  `-border`, `-success`, `-warning`, `-danger`, `-info` and their `-soft` variants).
- Spacing is a 4px grid: `--hms-space-1` 4px, `-2` 8px, `-3` 12px, `-4` 16px, `-5` 20px,
  `-6` 24px, `-8` 32px (plus `-half` 2px and `-1h` 6px for dense controls). No odd gaps
  (3/5/7/9/11/13px) in new or touched CSS.
- Radius `sm 6 / md 10 / lg 14 / xl 18 / pill`; text sizes 11/12/13/14/16/18/22px;
  font `--hms-font-sans` (Inter, Nirmala UI / Noto Sans Bengali for Bangla).
- Legacy variables (`--primary`, `--text`, `--border`… in `workspace-theme.css`; `--ap-*`,
  `--mx-*`, `--rf-*` on the public site) are aliases. Migrate a module's hard-coded colours
  to tokens when that module is redesigned; never all at once.
- Dark mode (Phase 8) will redefine the semantic tokens only, so components must not
  reference palette tokens directly where a semantic token exists.

## Components (no duplicates)

`static/css/components.css` + `static/components.js` are loaded on every workspace page via
`templates/workspace_theme.html`. Live reference: `/hospital/administration/ui-kit` (admin).

- Buttons `hms-btn` (`--primary`, `--accent`, `--danger`, `--ghost`, `--sm`, `--icon`),
  fields `hms-field` + `hms-input/select/textarea` (+ `hms-hint`, `hms-error`,
  `aria-invalid`), `hms-card` (`__header/__title/__body/__footer`), status `hms-badge--*`,
  `hms-toolbar`, `hms-table-wrap` + `hms-table` (`data-hms-sort`, `.is-num`),
  `hms-pagination`, `hms-tabs` (`data-hms-tabs`), `hms-empty`, `hms-skeleton`,
  layout `hms-page`, `hms-stack`, `hms-cluster`, `hms-grid` (`--hms-gap`, `--hms-grid-min`).
- JS: `HMS.toast(msg, {type})`, `HMS.confirm({...})` → Promise; declarative
  `data-hms-confirm="…"` on a form/submit button replaces `window.confirm`.
- The workspace colour reset (`workspace-theme.css`, `body.hospital-workspace :where(*)`
  with `!important`) strips any colour that is not `!important` with higher specificity.
  Component rules are scoped `:is(body.hospital-workspace, body.hospital-dashboard,
  body.hms-ui) .hms-x` with `!important` colours for this reason. Page CSS must follow the
  same pattern (scope under a page body class). Always screenshot to verify.
- Every page header carries `ws-banner`. Prefer server-rendered pages; avoid inline JS in new
  templates (put it in `static/*.js`).
- Printable documents (prescription, invoice, lab report, discharge) keep separate print
  templates with the hospital logo header.

## Roles (target for Phase 1)

Super Admin, Admin, Doctor, Nurse, Receptionist, Lab Technician, Pharmacist, Accountant.
Implement them as **presets of the existing page grants** (`user_permissions`), not a
second permission system. Administrators (`admins` table) are Super Admin/Admin.

## Security & data rules

- Permissions are **deny by default** (`legacy_views.enforce_user_page_permissions`). Every
  new hospital route must be in `ENDPOINT_PERMISSIONS`, `ADMIN_ONLY_ENDPOINTS` (the view
  must call `isadmin()`) or `OPEN_ENDPOINTS`; `test_route_access` fails otherwise.
- Idle sign-out: 30 minutes (`SESSION_IDLE_MINUTES`), `pulse_hms/session_idle.py` +
  `static/session-idle.js`. Automatic page reloads must set sessionStorage
  `hms:auto-reload=1`; full-screen display pages opt out with `<body data-hms-idle="off">`.
- Sign-in limits: 10 failures per address and 15 per account per 15 minutes
  (`care/views.py` login; account keys are hashed).
- New money fields: `DecimalField(max_digits=14, decimal_places=2)`; new dates:
  `DateField`/`DateTimeField`. Billing and stock writes run in `transaction.atomic()` with
  row locks; never compute stock from the whole ledger in Python for new code.
- Medical and financial records are never hard-deleted in new code: archive (soft delete)
  with who/when/why, and write an audit entry. Existing hard deletes are replaced in Phase 1.
- Raw SQL only with `?`/`%s` parameters; table names only from fixed whitelists.
- Large lists are paginated server-side. Do not read `.env`, patient databases or uploads
  for ordinary work. Backups: `docs/BACKUP_RESTORE.md`.
