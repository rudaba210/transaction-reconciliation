# Transaction Reconciliation Dashboard

A Django portfolio project with CSV reconciliation and exception review. Upload two synthetic CSVs or select **Load sample batch**. The page identifies exact matches, amount mismatches, missing entries, and duplicate references. Each result shows its source row numbers. Identical file pairs reuse the stored run.

## Run locally on Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver --insecure
```

Open http://127.0.0.1:8000. The local demo uses SQLite by default. The runserver flag serves local CSS with debug mode disabled. Use this server locally with synthetic data.

To use PostgreSQL, install psycopg with `python -m pip install "psycopg[binary]"` in the environment and set POSTGRES_HOST, POSTGRES_DB, POSTGRES_USER, and POSTGRES_PASSWORD before migrating. POSTGRES_PORT defaults to 5432.

## CSV format

Use UTF-8 and the columns reference, date, amount, and currency. Each file supports up to 1,000 transaction rows or 256 KB. Dates use YYYY-MM-DD. Amounts support up to four decimal places and are compared using Decimal. Sample files live in reconciliation/samples.

Run the tests with `python manage.py test` in the virtual environment.

## Try exception review

1. Run migrations to install the review, account, and session tables.
2. Create a local reviewer with a password of your choice using `python manage.py createsuperuser` from the project environment. The superuser can review exceptions immediately. Standard Django accounts need the reconciliation permission **Can add review decision** to resolve exceptions.
3. Load the sample batch. Select **Review** next to TX-101 and sign in.
4. Enter a resolution note and select **Mark resolved**. Reload to see the reviewer, timestamp, and note. The source amounts remain visible.

Review decisions are final in this milestone. Repeated submissions preserve the original note. Match suggestions are advisory and require human review.

## Filter and export results

Search by reference and filter by result or review state. Select Clear filters to restore the complete table. Download the sample CSVs to try the regular upload flow. Sign in to export the current run's exceptions and their open or resolved status as CSV.

## Try a corrected run

Click **Compare corrected sample** to see TX-101 change from an amount mismatch to a match. The sample also has two potential matches for TX-102. Suggestions apply only to entries with a missing reference on the other side and show up to five candidates sharing the amount, currency, and a date within one day.

Signed-in users can open **Run history**, search by run number or UTC date, and compare two saved runs. Currency totals include all uploaded rows, including duplicates, and show ledger minus provider. Earlier runs gain totals and suggestions when the same file pair is uploaded again.

Use **Validate files** to preview detected columns and row counts without saving a run. Invalid uploads offer a CSV of validation errors.

## Confirm a suggested match and prioritise differences

Open **Review** for an unmatched reference. If an available candidate is listed, choose it under **Decision**, enter a note, and select **Mark resolved**. The app records linked decisions for both references without altering the imported amounts or automatic matching results.

Use **Largest amount differences by currency** in the results table to prioritise amount mismatches. The table groups those discrepancies by currency and sorts by the largest absolute difference within each currency. For a saved comparison, sign in and select **Download comparison CSV**.
