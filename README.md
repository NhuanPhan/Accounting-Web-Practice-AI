# SmartLedger

A browser application for turning supplier invoices into an Excel purchase register. A workspace user can upload a batch, preview the extraction, handle exceptions, review exact totals and download a workbook. History retains each batch and the Excel file that was downloaded.

## Project planning

The Vietnamese planning documents cover [requirements and MVP scope](docs/PRD.md), [architecture](docs/ARCHITECTURE.md), [database design](docs/DATABASE_DESIGN.md), [technical design and testing](docs/TECHNICAL_DESIGN.md), and the [roadmap and review gate](docs/DEVELOPMENT_ROADMAP.md).

The [source layout](docs/ARCHITECTURE.md#cấu-trúc-mã-nguồn) maps Django routes, business modules, and tests by feature.

## Run locally

Install Python 3.11 or newer. On Windows, open PowerShell in the repository and run:

```powershell
.\run-local.ps1
```

The script installs dependencies in `.venv`, applies database migrations and starts the app at [http://127.0.0.1:8000](http://127.0.0.1:8000). Use `-Port 8001` if the default port is busy. For environment settings and hosted execution, see the [deployment guide](docs/DEPLOYMENT_GUIDE.md).

1. Open the application and choose **Create an account**. Enter a new company name to become its owner.
2. On **Supplier invoices**, upload the [synthetic XML sample](samples/example-invoice.xml) and choose **Process files**.
3. Open the invoice to see extracted values and the original. Open **View calculations** to see the totals and choose **Download Excel**. A mixed batch asks for confirmation before downloading only the ready invoices, and the workbook lists the excluded files.
4. Open **History** to open a batch again or download the exact saved workbook.
5. In **Settings**, the owner can group the summary by supplier and include source subtotal and tax amounts. **People** creates single-use invitations for processors or viewers and changes their roles.
6. Open **Utilities** for the user guide or to switch the interface between English and Tiếng Việt. SmartLedger remembers the language in this browser.

**View calculations** has separate views for batch totals, suppliers, tax rates, and invoice checks. The tax view shows line amounts per recorded tax rate and VAT explicitly broken down in XML. The workbook includes those tables and can trace an invoice check back to its source ID. Calculations only cover invoices included in the export. Missing values stay blank in Excel.

Open **Purchase costs** on an invoice to save an optional project or trip code, expense category, and a separate cost before tax in the invoice currency. SmartLedger allocates the cost by line value or quantity. Review the grouped results under **View calculations → Purchase costs** and the line allocations in Excel.

Run the Django tests with `.\run-tests.ps1`. The [test automation guide](docs/TEST_AUTOMATION.md) covers the optional Playwright browser suite and its isolated setup.

Workspace owners can clean up mistaken imports from the **More actions** menus in **Documents**, **Batch results**, and **History**. Document confirmation lists affected batches and requires a fresh review if that list changes. A deleted document is excluded from workspace lists, calculations, duplicate checks and future exports. Deleting a batch can also delete the listed documents used exclusively by that batch. Saved Excel snapshots stay available until explicitly deleted in **History**. Deleted records and their private files are retained internally with the deletion date and actor.

## Supported invoice files

Use up to 20 files in each batch, 2 MiB per file and 150 line items per invoice.

| File | Supported input |
|---|---|
| XML | One invoice in the demonstrated `DLHDon` structure, including `HDon` and the supported `DLieu` wrapper. |
| XLSX | One invoice per workbook. Use **Download the Excel input template** on the upload page. Enter one invoice on `Invoices` and its rows on the optional `Line items` sheet. Use text for invoice identifiers and replace formulas with their values. |
| PDF | One text-based invoice of up to five pages. Put each invoice field on its own line, with a label and a colon. Use the Excel header labels or their supported Vietnamese equivalents. Use `Item: Description \| Unit \| Quantity \| Unit price \| Amount \| Tax rate` for each line item, including empty positions. Enter ungrouped decimal amounts and use `YYYY-MM-DD` dates. |

The [downloadable PDF example](register/static/register/smartledger-invoice-example.pdf) shows the supported text-based layout. An invoice can contain lines like these:

```text
Invoice number: 0000123
Invoice symbol: C26DEMO
Invoice date: 2026-11-25
Seller tax code: 0000000001
Seller name: Example Supplier
Currency: VND
Subtotal: 100000
Tax amount: 10000
Total: 110000
Item: Transportation | trip | 2 | 50000 | 100000 | 10%
```

Coverage of supplier-specific layouts needs redacted samples. Scanned PDFs, OCR, legacy XLS, CSV, and XLSX imports that contain multiple invoices are follow-on work. The reconciliation tool reads a separate multi-row XLSX register.

## Calculations and access

Each batch export includes only eligible records in the selected upload. The app counts a byte-identical file once per batch and flags distinct files with the same business invoice key for review. A file reused in another batch refers to the saved original. The key is seller tax code, invoice symbol, and invoice number.

The summary adds source amounts by currency. Supplier grouping and source subtotal and tax sums are optional workspace settings. If any source subtotal or tax in a group is missing, its aggregate remains blank in Excel. The app preserves source values and does not recalculate VAT or convert currencies. Identifiers and high-precision values beyond Excel's numeric precision are written as text.

Owners manage people and calculation settings. Processors upload, correct and create exports. Viewers can open their workspace records and download existing files. New standalone registrations create separate workspaces. Invitation codes assign the selected role in an existing workspace.

## System user administration

On the machine hosting SmartLedger, run the following from the repository using the same environment and database configuration as the running app. Use the exact username of your existing active account.

```powershell
if (-not $env:ACCOUNTING_DATA_DIR) {
    $env:ACCOUNTING_DATA_DIR = Join-Path $env:LOCALAPPDATA 'AccountingWebPracticeAI/data'
}
.\.venv\Scripts\python.exe manage.py platform_owner "your-username"
```

This designates the first system owner. New registrations default to **User** at the system level. The system owner alone can grant and revoke **System admin** access from **User administration**. System admins can search accounts and lock or unlock standard users with a reason. The audit log records who performed each change and when. Locking an account ends its sessions. Before locking a company's last active owner, the system owner must transfer company ownership to another active member. Access to invoices and exports continues to follow workspace membership.

Run `manage.py platform_owner` with no username to look up the system owner, then `manage.py changepassword <username>` if the owner forgot their password. Run both commands on the host using the same Python and database settings. A password reset invalidates the old sessions.

When a company stops using SmartLedger, open its name from **User administration**. The system owner can archive a company they do not belong to with a reason and confirmation. Archiving blocks workspace access, invitation redemption and file downloads. Standard member accounts are locked for sign-in and their sessions expire. System managers retain access to system administration. Restore requires an active company owner and lets active members sign in again. Individual account locks and company records are retained. Both actions appear in the audit log.

## Reconcile an external register

Select **Reconcile** after signing in. Download the template and fill it from a separate register, or use an existing workbook with the same column labels in row 1. The app uses the `Invoices` sheet when present and otherwise reads the first sheet. Keep invoice identifiers as text and enter dates as Excel dates or ISO dates (`YYYY-MM-DD`). Use values in the six required columns because formula cells are flagged for review.

Choose the same date range for both sources. The comparison matches by seller tax code, invoice symbol, and invoice number, and reports missing entries, duplicate rows, and differences in invoice date, currency, or total. The submitted workbook is used for that comparison.

Back up the database, private originals and saved exports together. The startup script uses Windows local application data. Set `ACCOUNTING_DATA_DIR` to choose a different private location.
