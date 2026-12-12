# Doctor discovery improvements

The homepage now offers a doctor search that opens `/find-doctor`. The directory
searches active public doctors by name, specialty or qualification. Visitors can
combine a specialty with a maximum consultation fee, sort by name or fee, and
browse 12 results per page. Pagination links preserve their filters.

Visitors can compare up to three doctors by specialty, qualification and fee.
The shortlist survives reloads in the same browser and works across result pages.
It stores public doctor details in browser local storage. Search, filters and
profile links work without JavaScript; comparison also works without persistence
when browser storage is unavailable. Stored links are restricted to doctor pages,
and all inserted text uses safe DOM text methods.

The directory shows consultation fees, not appointment availability. Profile links
open the existing appointment calendar, which remains the source of availability.
Saved public details refresh when a selected doctor appears in the results again;
visitors should confirm current fees and times on the booking page.

## Validation

- `care.test_doctor_directory`: ten tests for public visibility, combined filters,
  sorting, malformed inputs, literal wildcard searches, output escaping,
  pagination and homepage integration. Run through Django's test runner using an
  isolated test database.
- `.venv\Scripts\python.exe scripts/test-doctor-directory.py`: Chrome checks for
  the three-doctor limit, persistence, removal, clearing, malformed or unsafe saved
  data, blocked storage and phone width. Uses a synthetic in-memory database.
- `.venv\Scripts\python.exe scripts/audit-responsive-layout.py --pages home,doctors --sizes 1440x900,768x1024,390x844 --report-name doctor-discovery.json`:
  checks both pages at desktop, tablet and phone sizes, with screenshots under
  `.tmp/responsive-audit/`.
- `node --check care/static/care/doctor-directory.js` validates JavaScript syntax.

## Release

Deploy the updated application source through the existing Railway build. There
are no new database migrations, packages, environment variables or external
service requirements for these features. The build collects the new CSS and JS.
Verify `/` and `/find-doctor` after deployment; compare doctors and open an
appointment profile on both desktop and mobile.

## Appointment calendar downloads

Upcoming confirmed appointments now offer **Add to calendar** on their receipt and
in My appointments. The private `/receipt/<id>/calendar` download uses the same
patient/guest ownership and staff/doctor scope checks as the receipt. Cancelled,
completed, serving, missed and past appointments cannot be exported.

The `.ics` file uses RFC 5545 formatting, explicit UTC timestamps converted from
Bangladesh appointment time, the session's appointment interval and a one-hour
display reminder. Calendar apps control whether and how reminders appear. The
file contains the doctor, serial, location and hospital contact details; it omits
patient names, phones, home addresses, medical notes and booking verification
tokens. A stable hashed event identifier supports identifying repeated exports.

This is a calendar snapshot, not a subscription. Changes and cancellations do
not update an imported event automatically. The receipt explains this limitation.
Patients should recheck their online receipt and update their calendar as needed.

`care.test_appointment_export` covers access, status/time restrictions, links,
private data omission, timezone conversion, reminders, UTF-8 folding and escaped
calendar text. Existing receipt download, ownership and cancellation tests also
pass. No new packages, migrations or service variables are required.

These changes cover public doctor discovery and calendar exports. SMS/email
delivery, online payments, account recovery and hospital administration workflows
remain separate features.
