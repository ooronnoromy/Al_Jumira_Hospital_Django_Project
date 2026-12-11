# Hospital and Care layout optimization

Implemented on 11 December 2026. The direction is a calm, precise hospital workspace: existing red/navy identity, compact navigation, readable patient and financial status, and restrained decoration.

## Original findings

- Shared hospital styles used animated button gradients and backdrop blur on many opaque panels. Sidebar spacing and page banners varied with several overlapping viewport rules.
- Care staff pages inherited public-site presentation: two-line promotional headings, 204px overview statistics, 22px form gaps, large section margins and a header that occupied multiple rows on phones.
- The hospital dashboard reserved at least 220px for its welcome panel. Administration included animated rings, a glass orb, floating tiles and seven animation definitions around a repeated logo.
- Patient report screens imposed a desktop maximum width and large gutters independently of the shared portal layout.
- The existing browser audit replaced every literal closing body tag, including strings inside the pharmacy receipt JavaScript. This corrupted its Medicine Sales test page and produced a false 515px document width at a 390px viewport. The audit now inserts its script only once, at the document's final closing body tag. Medicine Sales passed the corrected check without an application overflow workaround.

## Implementation and files

| Files | Result |
| --- | --- |
| `static/css/tokens.css` | Central header, sidebar, navigation, banner, public-section spacing, larger figure sizes and touch-control dimensions. Existing brand colors retained. |
| `static/css/workspace-responsive.css` | Compact shared header and navigation, matched sidebar/content offsets, consistent footer spacing, flexible filters and table containers. Specialized clinical fitting rules retained. |
| `static/css/workspace-page-banner.css` | Content-driven banners with 72px minimum height, 12px/16px padding and 22px headings. |
| `static/css/workspace-theme.css`, `static/css/workspace-sidebar.css` | Solid shared button feedback, shorter color transitions and removal of unnecessary panel backdrop blur. |
| `static/css/dashboard-final.css` | Smaller welcome area, 80px statistics, restrained quick actions, readable labels and visible keyboard focus. |
| `templates/admin_portal.html`, `static/css/admin_portal.css` | Static hospital logo replaces decorative animated markup; unused animation CSS removed. Smaller welcome/card/empty-state spacing. |
| `care/static/care/responsive-layout.css`, `care/templates/care/base.html`, `care/templates/care/booking_base.html` | Shared tokens, smaller public section gaps, fluid Care staff content, compact statistics, forms, filters, tables, responsive navigation and phone header. Populated schedule cards wrap their actions, and the staff footer collapses to one column on phones. Wide tables scroll within their wrappers. |
| `care/static/care/auth.css` | Shorter photo panel on phones/tablets, compact form spacing, solid submit action and static photo treatment. Floating labels, validation, password reveal and warning states retained. |
| `care/templates/care/dashboard.html`, `appointments.html`, `schedules.html`, `doctors.html`, `users.html`, `settings.html`, `audit.html`, `account.html` | Task-specific headings replace promotional two-line titles; overview section label clarified. Routes, forms and handlers retained. |
| `templates/medicine_sales_layout.html`, `templates/patient_portal/base.html` | Explicit shared token loading for standalone layouts. |
| `static/css/patient_portal.css`, `static/css/patient_portal_reports.css`, `templates/patient_portal/reports.html` | Compact portal header/cards, fluid report area, smaller identity sidebar and flexible report actions. |
| `static/css/patients_serial.css` | Reception-display brand and live state wrap safely on narrow phones. |
| `scripts/audit-responsive-layout.py` | Safe script insertion, richer synthetic fixtures, additional page coverage, dimension reporting, incremental results and an optional geometry-only sweep. |
| `docs/PROJECT_MAP.md` | Updated layout ownership, dimensions and audit instructions. |

No models, migrations, authentication rules, permissions, accounting logic, application APIs or clinical event handlers were changed. Separate clinical print templates were retained. Existing untracked `.claude/` content was preserved.

## Measurements

The baseline and first implementation pass used the same browser viewport and synthetic fixture setup. Final representative screenshots confirm the compact dimensions. The populated final fixtures also exercise a long patient name and a completed laboratory report.

| At 1366 × 768 | Before | After |
| --- | ---: | ---: |
| Care overview heading height | 101px | 28px |
| Care overview statistics height | 204px | 113px |
| Care schedule form gap | 22px | 12px |
| Care schedule form padding | 30px | 16px |
| Care schedule form top | 662px | 411px |
| Care staff header at 390 ? 844 | 153px | 65px |

The final hospital dashboard welcome panel measures 160px at 1366 ? 768; its earlier screen rules imposed a 220px minimum. Its summary cards measure 80px. Administration CSS decreased from 16,874 to 12,642 bytes (4,232 bytes removed), including the unused logo animations. This is a source-size measurement, not a runtime performance benchmark.

The schedule form remains a long, fully accessible form; it has not been clipped or forced into a fixed-height panel. Final synthetic queue fixtures also exercise populated table content and a long patient name.

## Verification

- `manage.py check`: passed.
- Targeted Django tests for the workspace shell, request integrity, one-click printing and UI kit: 25 passed.
- Existing sidebar and Back navigation Node tests: 27 passed.
- Additional patient-portal, route-access and selected Care tests: 27 passed; 2 PDF download tests failed because the native Chrome PDF process exited with code `2147483651`. Both failed again when retried after the layout browsers had closed. PDF export is not certified by this work.
- Browser geometry: 664 unique page/viewport combinations across 83 screen entries, including route aliases, with no unresolved overflow, clipped-text, header-overlap or desktop-action failures in the consolidated results. The eight viewports were 1920 ? 1080, 1440 ? 900, 1366 ? 768, 1280 ? 720, 1024 ? 768, 768 ? 1024, 390 ? 844 and 360 ? 800.
- The broad phone sweep initially flagged Care schedule/footer and reception-brand overflow. Scoped corrections passed focused retests. The consolidated report uses those later results; the earlier failing run is retained as evidence.
- Two early browser runs timed out. Geometry-only reruns and focused screenshot runs completed. The audit now checkpoints results and closes its dedicated browser gracefully.
- Python compilation of the audit script and `git diff --check`: passed.
- Representative screenshots reviewed: hospital dashboard, Care overview, sign-in, patient reports, administration, Medicine Sales and reception display, including laptop and phone samples. Final patient-report and reception screenshots were rechecked after their last edits.

Audit output and synthetic screenshots are under `.tmp/responsive-audit/`; before screenshots are under `.tmp/ui-before/`. These temporary files contain test data only and are not intended for deployment.

## Screen coverage

The shared layout changes reach the existing hospital workspaces. Browser coverage included the hospital and administration dashboards; owner overview and daily closing; patient registration, profiles and prescription history; admission and admission records; bed/ward setup; inpatient and discharge screens; pathology billing, bill history, reports, result entry, sample collection and due/return screens; pharmacy stock, sales, returns, monthly reports and supplier payments; transactions, collections, expenses and service-usage reporting; doctors/services, staff accounts, employees, duty/HR, follow-up, certificates, activity logs, print settings, advertisements and reception display. The UI kit was also audited.

Care coverage included the public home and doctor directory, booking entry and appointment form, both sign-in workspaces, patient account creation, staff overview/queue/schedules/doctors/users/settings/audit/account pages, and patient report login and a populated report library. Shared markup still renders according to existing permissions; every role-specific variation was not separately exercised.

The complete list of audit labels and source reports is in `.tmp/responsive-audit/ui-final-summary.json`.

## Limits

Browser snapshots use synthetic records and a read-only local fixture server. They check layout and run page scripts but do not submit live clinical forms. Most API endpoints are not served by the frozen fixture host, so polling/connectivity indicators in snapshots do not certify live service behavior. Automated geometry checks cannot certify visual hierarchy or every state of a complex application. Role-specific variations, every modal/error state, real printer pagination and live external integrations have not all been exercised. No runtime performance benchmark was performed. Removing animation definitions and panel blur reduces decorative work, but no loading-time or rendering-speed improvement is claimed.

The existing Tailwind build is unrelated to these hand-written stylesheet changes; no generated Tailwind output or new external dependency was introduced.

Design review used the local unslop skill by Damir Sokolovsky (CC BY 4.0): https://heydamir.design/unslop. This report records the project changes; the skill itself was not copied into the project.
