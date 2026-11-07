# Transaction accounting changes

The All Transactions page follows the supplied reference: shared hospital navigation, four summary cards, seven account heads, date range and ledger filters, transaction tabs, pagination, print, and CSV export. Data comes from saved hospital records; comparison percentages are not invented.

## Accounting rules

- Billing and cash collection are separate events. Do not sum the ledger Amount column across both types to calculate cash.
- Total Billing is billing issued in the period, less dated due discounts and return adjustments.
- Total Collection is cash collected in the period, less cash refunded in the period. Later due collections stay on their collection date.
- Total Due is the outstanding balance of all included bills as of the selected end date, including earlier unpaid bills.
- Today's Due shows the remaining receivables on doctor tickets, pathology bills, and discharge bills issued on the current hospital calendar date, after payments, discounts, and returns through today. It excludes older bills and stays independent of report filters.
- A return cancels the outstanding due and reverses the amount actually refunded. Any paid amount retained by the hospital remains net billing.
- Total Expenses includes recorded expenses. Expenses marked Due are pending payables and do not reduce net cash.
- Net cash is collections less refunds and paid expenses.
- Summary cards describe the selected date period; type/category/payment/search controls filter ledger rows. Print and export retain those filters.

The included account heads are doctor tickets, pathology bills, admission fees, discharge bills, visit returns, pathology returns, and daily expenses.

## Due settlements

All three collection endpoints now share validation and an atomic transaction. PostgreSQL row locks serialize cashiers collecting the same balance. The bill change, dated settlement record, and audit log commit together. Negative/nonfinite amounts, excessive collection plus discount, and returned bills are rejected. Discounts reduce billing and due without increasing cash. Reopening a saved discharge print form uses its saved bill instead of replacing collected payments.

The dashboard uses the same monthly billing rules, including admission fees and dated due discounts.

Migrations 0006 and 0007 create structured pathology/discharge settlements and recover matching historical settlements from the existing audit trail. Payment methods absent from historical audit records are labelled Unknown. Missing or ambiguous audit records cannot establish historical payment dates and are not guessed. Original doctor collections retain their existing structured history.

## Verification

- Full hospital PostgreSQL suite: 86 tests passed. The focused accounting/navigation/dashboard/expense suite includes 36 tests, including two simultaneous cashiers for each of the three due types, historical reports, discounts, refunds, rollback on audit failure, legacy recovery, pagination beyond 100 rows, filtered print, and CSV export.
- Existing database reconciliation: report outstanding equals stored outstanding; no doctor, pathology, or discharge balance inconsistencies found.
- Django system checks and migration drift checks passed.
- A broader SQLite run executed 173 tests and reported seven errors outside the transaction modules: two imports require a PostgreSQL target, and five appointment/routine test cases could not find their expected schedules. Five tests were skipped.
- Interactive browser inspection could not run because the browser access host was unavailable. Page rendering and controls are covered by Django response tests; visual equivalence has not been verified in a browser.
