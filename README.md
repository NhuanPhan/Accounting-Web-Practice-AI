# Accounting Web Practice AI

A two-user pilot for producing a purchase register from Vietnamese supplier invoice XML. It takes a batch of XML files through review and approval to an Excel workbook with invoice and line-item sheets.

## Project planning

The Vietnamese planning documents cover [requirements and MVP scope](docs/PRD.md), [architecture](docs/ARCHITECTURE.md), [database design](docs/DATABASE_DESIGN.md), [technical design and testing](docs/TECHNICAL_DESIGN.md), and the [roadmap and review gate](docs/DEVELOPMENT_ROADMAP.md).

## Run locally

Use Python 3.11 or newer. These commands use PowerShell on Windows.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

1. Open [Django admin](http://127.0.0.1:8000/admin/) and sign in with the account you created.
2. Create a Company. Create the second user in **Users** and create a Membership for each user in that Company, including for your own account if you will also review invoices.
3. Open the [purchase register](http://127.0.0.1:8000/). Upload the [synthetic sample](samples/example-invoice.xml), sign in as the reviewer if desired, open the invoice, approve it, and export the workbook.

Run the integration checks with `python manage.py test` in the activated environment.

## Pilot scope

- The import recognizes the demonstrated `DLHDon` structure, including the direct `HDon` wrapper and a single invoice within a `DLieu` envelope. The pilot records the source version and checks the structure. Coverage of supplier-specific variants needs redacted samples.
- A batch accepts up to 20 XML files of up to 2 MB each and 150 recognized lines per invoice. Identical uploads are skipped per company. A matching seller tax code, invoice symbol, and invoice number raises a duplicate warning and only one matching invoice can be approved.
- Reviewers can change extracted fields and need to state a reason for corrections or approval with a remaining warning. The original is retained and past review snapshots are recorded. Approved records are locked for this pilot.
- An export includes all approved invoices in the company. Identifiers are written as text. Amounts exceeding 15 significant digits are also written as text to retain their precision.

## Reconcile an external register

Select **Reconcile** after signing in. Download the template and fill it from a separate register, or use an existing workbook with the same column labels in row 1. The app uses the `Invoices` sheet when present and otherwise reads the first sheet. Keep invoice identifiers as text and enter dates as Excel dates or ISO dates (`YYYY-MM-DD`). Use values in the six required columns because formula cells are flagged for review.

Choose the same invoice date range for both sources. The comparison matches by seller tax code, invoice symbol, and invoice number, and reports missing entries, duplicate rows, and differences in invoice date, currency, or total. The comparison does not save the uploaded workbook or update approved invoices.

SQLite and private originals are stored in the ignored `.local-data` directory by default. Back up the database and originals together. Use `ACCOUNTING_DATA_DIR` to place both outside the checkout, for example on a private local disk. The local development server is intended for loopback use. PostgreSQL can be configured through `ACCOUNTING_DB_HOST`, `ACCOUNTING_DB_NAME`, `ACCOUNTING_DB_USER`, `ACCOUNTING_DB_PASSWORD`, `ACCOUNTING_DB_PORT` and `ACCOUNTING_DB_SSLMODE` after installing the `psycopg` driver. Remote deployment needs HTTPS and persistent storage, plus a unique `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, and explicit `DJANGO_ALLOWED_HOSTS`.
