# Project audit — 2 November 2026

Reviewed the Django configuration and routes, shared identities, appointment
workflows, hospital permissions, pharmacy sales and returns, pathology billing,
financial reports, import utilities, deployment files, templates, and JavaScript.
Existing settings and collection-history work was retained.

## Fixes

| Area | Fault | Change |
| --- | --- | --- |
| Pharmacy sales | Duplicate product lines could exceed available stock. Concurrent cashiers could sell the same remaining inventory. | Validate cumulative quantities and serialize ledger reads/writes with PostgreSQL transaction locks. |
| Pharmacy input | Malformed JSON, fractional quantities, NaN/infinity, and oversized quantities could crash or corrupt billing. | Validate object/list shapes, integer ranges, and finite amounts before writing. Cap each line discount at its line value. |
| Pharmacy returns | Repeated item IDs could duplicate refunds and stock credits. Concurrent returns could exceed the sold quantity. | Deduplicate IDs and serialize returns with the pharmacy ledger. |
| Refund amounts | Returns ignored invoice discounts and could refund more than the customer paid. | Allocate invoice discounts/tax to merchandise and cap cash refunds at actual payment less previous refunds. Exclude delivery charges; show the same limit in the return form. |
| Financial writes | A caught database exception could commit a sale, refund, or pathology bill without all its dependent records. | Roll back the complete workflow transaction on failure. |
| Invoice numbers | Counting existing invoices reused an occupied number after an earlier invoice was deleted. Concurrent inserts could collide. | Allocate the next numeric suffix under a transaction lock for pharmacy sales, pharmacy returns, and pathology bills. |
| Sessions | Patient sessions survived password changes in another browser. | Stamp all account sessions with a credential fingerprint; refresh the current session after a password change and reject stale sessions. Existing patient sessions without a stamp must sign in again. |
| HTTP methods | Some hospital deletion and clinical update routes accepted GET/HEAD, bypassing POST CSRF checks. | Require POST for dedicated mutation endpoints. Existing forms already submit POST. |
| Request lifecycle | Worker thread locals retained completed hospital requests. | Restore/clear the current request in a finally block, including error paths. |
| Reports | Extreme valid dates could overflow previous-month/day calculations. | Reject date boundaries that cannot support the report calculations and use the normal fallback range. |
| CSV | HR exports started with garbled BOM text. | Emit the actual UTF-8 byte-order mark. |
| Catalog/stock | Nonfinite catalog prices and stock amounts could enter the database. | Reject nonfinite prices and quantities outside the database integer range. |
| Templates | Service names were interpolated into JavaScript confirmation strings using HTML escaping. | Encode confirmation arguments as JSON to preserve quotes as data and prevent script injection. |
| Combined routes | Monthly pharmacy deletion forms posted to paths without the hospital prefix. | Generate actions with Django URL reversal. |

## Validation

New regression modules:

- `hospital/test_pharmacy_integrity.py`: invalid inputs, cumulative stock,
  invoice gaps, failure rollback, duplicate returns, payment-limited refunds,
  and real concurrent PostgreSQL cashier requests.
- `hospital/test_request_integrity.py`: safe methods, request cleanup,
  pathology write rollback, invoice gaps, and finite amounts.
- `hospital/test_report_integrity.py`: date boundaries, CSV bytes, catalog and stock validation.
- `care/test_session_integrity.py`: patient password changes and administrative resets.

Run from the project root:

```powershell
python manage.py test hospital care --noinput
python manage.py check --database default
python manage.py makemigrations --check --dry-run
```

The original 186-test baseline passed. The expanded full suite passed all 207
tests on PostgreSQL, including concurrent cashier requests. After the final
template fixes, all six report/template integrity tests also passed (including
two newly added cases). JavaScript syntax checks passed for all 15 standalone
scripts and the changed medicine-return inline script. Django checks, migration
consistency, pending-migration checks, and Git whitespace checks passed.

## Practical limits

This was a source and automated integration audit, not an interactive browser
acceptance test or a production load test. No live patient records were modified,
and no deployment was performed. PostgreSQL table locks prioritize correctness
for the current ledger schema; high-volume installations may benefit from
dedicated inventory balance rows and database-backed invoice sequences. Existing
historical financial records were not rewritten by these fixes.
