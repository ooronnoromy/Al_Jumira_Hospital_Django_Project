# Project map for focused edits

Inspected 2026-11-16. This is a source navigation reference, not a runtime, security, or visual certification. No application behavior or database records were changed during inspection.

## Start here

One Django project serves two connected applications on the same database. Most hospital business logic is still in `hospital/legacy_views.py` (9,055 lines at inspection); focused modules handle newer workflows. Care routes and nested handlers live in `care/views.py` (1,005 lines). Do not read these entire files for a small task: locate the relevant function first.

| Area | Entry points / ownership |
| --- | --- |
| Configuration | `pulse_hms/settings.py`; loads environment configuration, database, template engines, middleware, static storage, session/security options. `pulse_hms/security.py`: proxy client-IP middleware (`TRUST_PROXY_FORWARDED_FOR`, on by default on Railway), Django admin sign-in limit, `Permissions-Policy`. Route-access regression sweep: `hospital/test_route_access.py` (add new public pages to its `PUBLIC_PAGES`) |
| Combined URLs | `pulse_hms/urls.py`: `/healthz/`, `/admin/`, `/patient-portal/`, shared hospital login/logout, `/hospital/`, then Care at `/` |
| Hospital routes | `hospital/urls.py`: explicit Django `path()` entries; most handlers wrapped in `compat.legacy_view` |
| Public/booking routes | `care/urls.py` calls `care.views.create_app()`; `care/runtime.py` registers decorated routes as Django URLs |
| Hospital templates/assets | `templates/`, `static/css/`, `static/*.js` |
| Public/appointment templates/assets | `care/templates/care/`, `care/static/care/` |
| Persistence | `hospital/models.py`, `care/models.py`, respective migrations; raw SQL and ORM coexist |
| Local launch | `start_server.cmd`, `start_local.cmd`, `manage.py` (selects `.venv`/`venv` when appropriate) |
| Deployment | `Dockerfile`, `railway.json`, `scripts/railway_start.sh`, `RAILWAY.md` |

## Feature ownership

Hospital URL suffixes below are under `/hospital/`. Templates listed without a directory live in root `templates/`; hospital CSS lives in `static/css/`, JS in `static/`. `legacy` means `hospital/legacy_views.py`; find its named function rather than loading the whole file.

| Requested feature | Backend starting point | Template / design starting point |
| --- | --- | --- |
| Public homepage `/` | `care/views.py::home`, shared context in `create_app` | `care/home.html`, `care/base.html`; `care/static/care/{public,new-look,modern,refresh,responsive-layout}.css`; inspect cascade before editing |
| Public header/footer/contact | `care/views.py` context/settings | `care/base.html`, `care/contact_fab.html`, `contact-fab.css/js` |
| Sign in / register / setup `/login`, `/login?workspace=hospital`, `/register`, `/setup` | Care `login`, `register`, `setup` (one template, `mode` + `login_workspace`) | `care/auth.html`: framed `images/hospital-building.jpg` panel + form on white with floating labels (`placeholder=" "` drives `:placeholder-shown`). Page-scoped `auth.css` (selectors start `body .auth-premium` to outrank later global layers); height tiers (820/700/620/520/460px) keep the whole form on screen without scrolling. `auth.js` sets `--ap-offset` (real header height), password reveal, Caps Lock note, busy submit; CSP needs it as a file, not inline. |
| Public doctor directory `/find-doctor` | Care `doctors_public` | `care/doctors_public.html` plus `care/base.html` assets |
| Booking `/book-appointment`, `/doctor/<did>`, `/book/<sid>` | Care `book_appointment_page`, `doctor_detail`, `booking_page`, `book`; `booking_validation.py`, `appointment_calendar.py` | `care/doctor_detail.html`, `care/booking_base.html`; `appointment-dashboard.css`, `booking.js`. Verify active template; `book_appointment.html` also exists |
| Appointment staff `/workspace/*` | Care `dashboard`, `appointments`, `schedules`, `doctors`, `users`, `settings`, `audit_page` | Corresponding `care/*.html`; shared base assets. Schedule generation: `weekly_schedules.py` |
| Receipts / QR verification | Care `receipt`, `receipt_download`, `verify` | `care/receipt.html`, `care/receipt_shell.html`, `care/verify.html`, `receipt.css` |
| Hospital dashboard `dashboard` | legacy `dashboard`; `dashboard_data.py` | `dashboard.html`, `dashboard-final.css`, `dashboard.js` (custom shared navigation integration) |
| Registration `patients-registration` | legacy `patients_registration`, `add_patient`, `search_registered_patient`; `care_appointment_lookup.py`, `patient_identity.py` | `patients_registration.html`; `patients_registration.css`, `registration-{sidebar,reference,desktop}.css`, `patient-lists.css`; `care-appointment-picker.js`, `patient-live-updates.js`; substantial inline JS |
| Patient profiles `patients-info` | legacy `patients_info`, `edit_patient_profile`; `patient_profile.py` | `patients_info.html`, `patient_profile_*` partials; `patient-profile-modern.css`, `patient-profile.js` |
| Tickets / registration print | legacy `ticket_print`, `patient_visits_print`, `patient_pathology_print` | Corresponding print templates; `ticket_print.css`, `ticket_thermal.css` |
| Prescription overview/history `prescriptions*` | `prescription_workspace.py`, `prescription_records.py` | `prescription_dashboard.html`, `prescription_patients.html`, `patient_prescription_history.html`, `prescription_workspace_base.html`; `prescription-workspace.css/js` |
| Prescription editor `doctor-prescription` | legacy `doctor_prescription`, draft/queue handlers; `prescription_records.py` for save/search/create/history | `doctor_prescription.html`; `prescription-{reference,typography,modern,shortcuts,preview-workspace,pad,editor,patient-entry,today,print-reference}.css`; page-specific `prescription-*.js` and inline scripts |
| Prescription test/medicine selectors | `service_test_catalog.py`, `prescription_billing.py`, `prescription_discounts.py`, `prescription_medicines.py` | `prescription-test-catalog.js`, `prescription-medicine-catalog.js`; medicine management `prescription_medicines.html` |
| Prescription shortcuts/signatures | `prescription_shortcuts.py`, `prescription_signatures.py`, `signature_images.py` | `prescription-shortcuts.js/css`, `prescription_doctor_sign.html`, `prescription-doctor-sign.js/css` |
| Prescription print | legacy `doctor_prescription_print`, `saved_doctor_prescription`; `prescription_print.py`, `report_barcodes.py` | `doctor_prescription_print.html`, print-specific prescription CSS/JS; also editor print preview rules |
| Pathology billing `test-billing` | legacy `test_billing`, bill details/print/return/due handlers; `additional_tests.py` | `test_billing.html`, `day_wise_pathology_bills.html`; `test_billing.css`, `test-billing-*.css`, `additional-test*.css/js`; inline JS |
| Pathology billing desktop fit | Screen-only rules at the end of `static/css/test-billing-viewport.css` | From 700px of usable frame width, billing retains tests / selected tests / summary in one row. The working grid fits the frame height and the lists scroll internally; Save & Print stays at the bottom of the summary. Compact controls apply on narrow or short desktops; bills history and phone layouts are excluded. `audit-responsive-layout.py` checks aligned columns and visible desktop Save & Print. |
| Pathology processing / sample collection | legacy `pathology_dashboard`, `sample_collect`, status/result handlers | `pathology_dashboard.html`, `sample_collect.html`; `pathology-result-workspace.css/js`, `sample-collect.css` |
| Lab report print/settings | legacy `pathology_result_print`; `pathology_print_settings.py`, `report_barcodes.py` | `pathology_result_print.html`, `pathology_signatories.html`, `admin_pathology_print_settings.html`; corresponding print/admin CSS |
| Semen Analysis structured results | `semen_analysis.py` defines fields, validation and readable result serialization; legacy `save_pathology_result` | Compact native dialog in `pathology_dashboard.html` / `pathology-result-workspace.js`, with grouped findings and Save/Print actions; dedicated table in `pathology_result_print.html`, also used by `patient_report_pdf.py`. Add Service offers a catalog preset; existing results remain protected. No schema change. |
| Urine R/E and P/T structured results | `urine_analysis.py` (fields, reference values, matched test names); legacy `save_pathology_result` | Shares the Semen popup dialog (`#urineEditor` section, selected in `pathology-result-workspace.js` by `data-test-names`); "Clinical Pathology Report" table with Reference Value column in `pathology_result_print.html` and `patient_report_pdf.py`. Add Service has Urine for R/E / P/T presets. |
| Patient report portal `/patient-portal/` | `patient_portal_urls.py`, `patient_portal.py`, `patient_report_pdf.py` | `patient_portal/{base,login,reports}.html`; `patient_portal*.css`, `patient-portal-reports.js` |
| Admission/inpatients/discharge | legacy `admissions`, `inpatient_*`, `add_inpatient_*`, `discharge_*` | `admission.html`, `inpatient_dashboard.html`, `discharge_bill.html`, related print/due templates; `admission-reference.css`, `inpatient-modern.css/js`, corresponding discharge CSS; inline scripts |
| Medicine workspace/stock/sales/returns | `medicine_workspace.py`, legacy `medicine_*`, `medicine_suppliers.py` | `medicine_dashboard.html`, `medicine_stock_dashboard.html`, `medicine_sales.html`, `medicine_sales_layout.html`, other `medicine_*.html`; `medicine-sales-reference.css` and matching module CSS/JS; inline sales script |
| Supplier payments | `medicine_suppliers.py`, `medicine_workspace.py` | `medicine_payments.html`, `medicine_payments.css`, `medicine-payments.js` |
| Accounts / due collections | legacy accounts and due handlers; `transaction_workspace.py::collect_due` | `accounts_dashboard.html`, `due_collection_hub.html`, doctor/test/discharge due templates; matching CSS |
| Transactions / collection history / expenses | legacy delegates to `transaction_workspace.py`, `collection_history_workspace.py`, `expense_workspace.py` | `all_transation.html`, `collection_history.html`, `daily_expenses.html`; matching CSS/JS and print templates |
| HR/duty | `hr_reports.py`, legacy `duty_management`, `duty_management_dashboard` | `hr_reports.html`, duty templates; `hr-reports.css`, `duty-modern.js`, duty CSS |
| Doctors / service catalog | legacy `doctors`, doctor CRUD, `services`, service CRUD | `doctors.html`, `add_doctor.html`, `services.html`, `service_catalog_parts.html`; `doctors-modern.css/js`, `doctor-form-modern.js`, `service-catalog.css/js` |
| Certificates | `certificates.py`, `models.py::Certificate` | `certificates.html`, `certificate_print.html`, `certificates.css`, `certificate_print.css`, `certificate-print.js` |
| Staff accounts / permission matrix | legacy `PAGE_OPTIONS`, `ENDPOINT_PERMISSIONS`, permission helpers and account handlers; `staff_roles.py`, `care/identity.py` | `registered_users.html`, `permission_matrix.html`, `admin_portal.html`; `permission-matrix.css/js` |
| Install hospital website as an app | `app_install.py` serves public `/hospital/app.webmanifest` and `/hospital/app-worker.js`; existing login still protects the workspace | Administration `admin_portal.html` Install App button and instructions; `hospital-app-install-ui.js` calls the top-level controller in `hospital-app-install.js`. `workspace_theme.html` includes `app_install_head.html` so the iframe shell and dashboard capture browser install events. Logo icons: `static/pwa/`. Worker uses live network requests only, with a generic connection fallback; it stores no hospital responses. |
| Employee directory / profiles `administration/employees*` | `employees.py`, `models.py::Employee`, migration `0021_employee_profiles` | `employees.html`, `static/css/employees.css`; administration sidebar after Pathology Print Settings. Admin-only create/edit/view, photos, contact/employment/emergency details, search and pagination; profiles do not create login accounts. |
| Service usage report `administration/service-usage` | `service_usage.py` (read-only; counts `test_bill_items` by bill date, excluding returned bills; day-wise per month or month-wise per year; search, unused services, CSV export) | `service_usage.html`, `service-usage.css`; Administration sidebar link "Service Usage"; admin-only. Tests: `test_service_usage.py`. |
| Owner dashboard / daily closing `administration/owner-dashboard`, `administration/daily-closing` | `owner_dashboard.py` (admin-only, read-only). Money comes from `transaction_workspace.build_report` (events carry a `doctor` label for attribution only), so totals equal All Transactions; adds trend, income per doctor, busiest hours, top tests, pharmacy, unpaid bills. Tests: `test_owner_dashboard.py`. | `owner_dashboard.html`, `daily_closing.html`, `owner-dashboard.css`, `owner-dashboard.js` (print button). Charts are HTML/CSS bars sized by CSS variables; Administration sidebar links. Automatic WhatsApp sending of the closing is not built yet. |
| Bed board / wards & beds `bed-board`, `bed-board/setup` | `bed_board.py`; models `Ward`, `Bed`, `BedEvent` (migration `0022_bed_board`). Occupied = admission with status Admitted and `room_number` = bed label (never stored); Cleaning = last discharge later than `Bed.ready_since`. First use creates beds from legacy `BED_NUMBER_OPTIONS`. Legacy `admissions` locks the chosen bed and rejects cleaning/maintenance beds. Page key `bed_board`; `BED_BOARD_PAGES` also admits admission/inpatient staff; setup admin-only. Tests: `test_bed_board.py`. | `bed_board.html`, `bed_setup.html`, `bed-board.css`, `bed-board.js` (60 s refresh when idle); admission form Bed No options in `admission.html`. |
| Reception display / advertisements | legacy `patients_serial*`, `hospital_advertisement*`, queue functions | `patients_serial.html`, `hospital_advertisement.html`, matching CSS/JS; uploads configured through `ADVERTISEMENT_ROOT` |

## Shared behavior that needs special care

- Administration now has a dedicated sidebar group in `templates/workspace_navigation.html` and a dashboard in `admin_portal.html`. Account, logs and pathology settings pages use it automatically for administrators; other tools opt in with `workspace=administration`. The main Administration link opens a top-level page. Dashboard totals and recent activity still come from `legacy_views.admin_portal`. The overview uses page-scoped `admin_portal.css`, informational metric cards, an account-distribution chart and the recent-activity panel; tool buttons remain in the sidebar.
- Hospital rendering uses Jinja through `hospital/jinja2.py` and `hospital/compat.py`, including Flask-style `url_for`, request/session proxies, SQL translation, permission enforcement, CSRF and response conversion. Care uses its own `runtime.py` and Jinja environment. Do not assume these are ordinary Django template files or Flask applications.
- Current hospital navigation uses a persistent iframe shell: `hospital/navigation.py::wants_workspace_shell`, `compat.render_template`, `workspace_shell.html`, `workspace_start.html`, `workspace_end.html`, and `workspace-sidebar.js`. Browser document requests and iframe/content requests can render differently. `Sec-Fetch-Dest` and `_workspace` matter. Dashboard and reception displays have exceptions.
- Page headings: every hospital workspace page header carries `class="... ws-banner"`, styled centrally by `workspace-page-banner.css` (light panel with `static/images/workspace-banner-hospital.jpg` on the right, shared typography, light secondary buttons). Add `ws-banner` to the header of any new page; don't restyle it per page. Exceptions: the dashboard welcome banner, full-screen tools (Pathology Result Entry, prescription editor, Medicine Sales) and pages without a page title (Registration, Admission, Day Wise Bills, Print Settings, Patients Profile). Only Pathology Reports, the prescription editor and Pathology Result Entry use `data-workspace-layout="full-width"` (no sidebar); everything else uses the standard sidebar and top bar.
- `workspace_theme.html` loads styles in this order: `workspace-theme.css`, `workspace-dashboard.css`, `workspace-new-look.css`, `workspace-sidebar.css`, `workspace-responsive.css`, `workspace-page-banner.css`. Page styles may load afterward. Navigation definitions live in `hospital/navigation.py`; permission definitions live in `legacy_views.py`. Back navigation also uses `workspace-back.js` and related templates.
- Desktop sizing: `workspace-responsive.css` reduces the sidebar to 208px on 761–1200px viewports and the shared header to 56px on short desktop windows. Embedded content keeps its own full-width viewport. Registration selects its two-column form from 700px of usable content width; `registration-desktop.css` adjusts fields, payment and actions for short/narrow desktops. Phones retain a flowing single-column form. Workspace page roots, the dashboard and Medicine Sales use the available content width with compact 10px side gutters; module root containers no longer impose narrower maximum widths or duplicate horizontal padding. Sidebar sizing remains independent. Above 1440px, the public `.care-container` uses the available width with 20px side gutters. `scripts/audit-responsive-layout.py` audits the shared shell and representative modules, including registration column count and visible desktop save actions, using synthetic records only. `--suite full` covers every argument-free hospital page plus the Care staff `/workspace/*` pages at monitor sizes and Windows 125%/150% scaling, and also flags whole-page horizontal scrolling and clipped text; split it across parallel runs with `--sizes` and `--report-name` (one run is about 30 minutes).
- Public `care/base.html` loads `app.css`, `public.css`, page styles, `new-look.css`, `modern.css`, `refresh.css`, `contact-fab.css`, `responsive-layout.css`. This is layered styling: a matching filename alone does not prove which rule wins.
- Large templates such as registration, prescription, admission, medicine sales, and test billing contain inline JS as well as external assets. Search IDs/classes and handlers before changing markup.
- Print documents have separate templates/styles and permission grants. Shared styles marked `media="screen"` do not apply to paper. Check both browser shell behavior and print flow when a change affects navigation or document sizing.
- Identity bridging lives in `care/identity.py` and `care/shared_views.py`. Care session keys are namespaced `care:*`; hospital uses `user_id`, `role`, `username`. Django admin authentication is separate.
- Hospital and Care patient/appointment records are distinct. Explicit identity/doctor links, `care/registration_capacity.py`, and `care/patient_serials.py` coordinate them. Preserve booking validation, capacity accounting, locking and uniqueness rules.
- Database settings use `DATABASE_URL` first, then explicit development SQLite opt-in, otherwise PostgreSQL variables. Requests are atomic. `care/runtime.py` adds locking and table prefixes; hospital SQL passes through `compat.DatabaseAdapter`.
- Cash collected, billing, outstanding dues, discounts, returns and supplier payments have distinct accounting rules. Read `docs/transaction-accounting.md` before changing calculations. Migrations and import commands are not routine verification tools.
- Development static URLs receive file revision values through adapters/cache middleware; production uses WhiteNoise manifest storage. Check actual source references before editing similarly named older assets.

## Fast source lookup

`docs/PROJECT_INDEX.json` statically indexes 154 Python files (including tests, migrations and commands), 125 templates, and 162 CSS/JS files, excluding vendored assets. It contains symbol line/end ranges, imports, model field names, Care route decorators, template inheritance/includes, ordered literal asset filenames, IDs, inline script/style counts, and asset comment positions. Dynamic template/asset references and JavaScript call graphs are not resolved. Do not dump the whole index into a conversation.

Example targeted lookup in PowerShell:

```powershell
@'
import json
from pathlib import Path
x = json.loads(Path('docs/PROJECT_INDEX.json').read_text(encoding='utf-8'))
print(x['templates']['templates/test_billing.html'])
print([s for s in x['python']['hospital/legacy_views.py']['symbols'] if s['name'] == 'test_billing'])
'@ | .\.venv\Scripts\python.exe -
```

Use `rg -n 'function_name|selector|element_id' <specific-files>` and bounded file reads next. Source edits invalidate line ranges; confirm before using them. The inspection generator is in ignored `.tmp/build_project_index.py` locally and is not a maintained project dependency.

## Verification selection

- Match a behavioral change to existing `hospital/test_<feature>.py` or `care/test_*.py`; broad suites are in `hospital/tests.py` and `care/tests.py`. SQL locking/concurrency and import tests may require PostgreSQL and test database creation privileges.
- Navigation changes: `hospital/test_workspace_shell.py`, `hospital/test_request_integrity.py`, and `scripts/test-workspace-{sidebar,back}.cjs`.
- Frontend scripts have targeted checks under `scripts/test-*.cjs` and `scripts/test-*.py`. Inspect their prerequisites before running; some depend on a browser/server or create fixtures.
- Django configuration: `.venv\Scripts\python.exe manage.py check`. JavaScript syntax: `node --check <changed-script>`. Do not run database migrations, seed scripts, or imports for a design edit.
- For visual changes, verify the requested screen and affected breakpoints/print view when browser access is available. Static inspection cannot certify visual appearance.

## Existing references and limits

`README.md`, `docs/NEW_LOOK.md`, `docs/WORKSPACE_NAVIGATION.md`, `docs/transaction-accounting.md`, `docs/PROJECT_AUDIT_2026-11-02.md`, and `RAILWAY.md` provide historical context. Some descriptions are stale: navigation documentation describes no iframe swapping, while current source implements an iframe shell; older hero image descriptions also differ from current homepage references. Prefer current routes/templates/assets.

Environment secrets, patient database contents, uploads, virtual environments, vendored libraries and binary image contents were not inspected. No server, browser visual audit, database operation, migration or regression suite was run for this documentation-only task. Existing untracked `.claude/` content was left untouched.
