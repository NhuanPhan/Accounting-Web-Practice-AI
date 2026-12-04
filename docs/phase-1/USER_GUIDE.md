# SmartLedger Phase 1 user guide

A browser application for turning supplier invoices into an Excel purchase register. A workspace user can upload a batch, preview the extraction, handle exceptions, review exact totals and download a workbook. History retains each batch and the Excel file that was downloaded.

## Thử nhanh trên dev

1. Mở **Create an account**. Với công ty mới, bấm **Request a company creation code** để mở biểu mẫu riêng. Chọn **Back to registration** để quay lại. Với công ty hiện có, mã mời hợp lệ tự điền tên công ty.
2. Vào **Supplier invoices**, kiểm tra danh sách tệp đã chọn rồi bấm **Process files**. Mở kết quả lô để rà soát và xem **View calculations → Download Excel**.
3. Để đối chiếu, lấy một bản sổ mua hàng độc lập của đúng công ty và kỳ, xem trước hóa đơn trong **Reconcile** rồi tải tệp Excel lên.
4. Mở **Utilities** để đổi ngôn ngữ, giao diện sáng/tối hoặc xem hướng dẫn trong app. Chủ công ty có thể theo dõi yêu cầu duyệt trong **Company administration**.

## Run locally

Install Python 3.11 or newer. On Windows, open PowerShell in the repository and run:

```powershell
.\run-local.ps1
```

The script installs dependencies in `.venv`, applies database migrations and starts the app at [http://127.0.0.1:8000](http://127.0.0.1:8000). Use `-Port 8001` if the default port is busy. [Deployment guide](../DEPLOYMENT_GUIDE.md)

1. For a new company, select **Request a company creation code** on **Create an account**. Submit the company name, desired username and contact email on the request page. Use **Back to registration** to return to the account form. System admins can see the request under **User administration → Company code requests**. The System Owner generates a one-time code for that request and shares it manually. Open **I already have a company creation code**, enter the code with the same company name and username, and create the account. Sign in from the confirmation page.
2. On **Supplier invoices**, select files, verify the displayed filenames and choose **Process files**. [Synthetic XML sample](../../samples/example-invoice.xml)
3. Open the invoice to see extracted values and the original. Open **View calculations** to see the totals and choose **Download Excel**. A mixed batch asks for confirmation before downloading only the ready invoices, and the workbook lists the excluded files.
4. Open **History** to open a batch again or download the exact saved workbook.
5. In **Settings**, the owner can group the summary by supplier and include source subtotal and tax amounts. In **Company administration**, the owner can create single-use invitations for processors or viewers and change member roles.
6. Open **Utilities** for the user guide or to switch the interface between English and Tiếng Việt. SmartLedger remembers the language in this browser.

The overview shows four recent uploads in a collapsible panel. **Documents** and both **History** tabs show six records per page and keep active filters when changing pages. Upload history searches by batch ID or filename. Excel export history also searches by username. On supported tables, click a column heading once for ascending order, again for descending order, and a third time to restore the default. Use **×** to clear the search term or **Clear filters** to reset the full filter form.

**Utilities** also provides Light and Dark themes. **Settings** shows the workspace and system roles and opens a dedicated password change screen. Generated Excel workbooks use Vietnamese column headings. The importer also accepts English headings from earlier versions.

**View calculations** has separate views for batch totals, suppliers, tax rates, and invoice checks. The tax view shows line amounts per recorded tax rate and VAT explicitly broken down in XML. The workbook includes those tables and can trace an invoice check back to its source ID. Calculations only cover invoices included in the export. Missing values stay blank in Excel.

Open **Purchase costs** on an invoice to save an optional project or trip code, expense category, and a separate cost before tax in the invoice currency. SmartLedger allocates the cost by line value or quantity. Review the grouped results under **View calculations → Purchase costs** and the line allocations in Excel.

Search accepts accented or unaccented Vietnamese in document, history, reconciliation and administration filters.

Workspace owners can clean up mistaken imports from the **More actions** menus in **Documents**, **Batch results**, and **History**. Document confirmation lists affected batches and requires a fresh review if that list changes. A deleted document is excluded from workspace lists, calculations, duplicate checks and future exports. Deleting a batch can also delete the listed documents used exclusively by that batch. Saved Excel snapshots stay available until explicitly deleted in **History**. Deleted records and their private files are retained internally with the deletion date and actor.

## Supported invoice files

Use up to 20 files in each batch, 2 MiB per file and 150 line items per invoice.

| File | Supported input |
|---|---|
| XML | One invoice in the demonstrated `DLHDon` structure, including `HDon` and the supported `DLieu` wrapper. |
| XLSX | One invoice per workbook. Use **Download the Excel input template** on the upload page. Enter one invoice on `Invoices` and its rows on the optional `Line items` sheet. Use text for invoice identifiers and replace formulas with their values. |
| PDF | One text-based invoice of up to five pages. Put each invoice field on its own line, with a label and a colon. Use the Excel header labels or their supported Vietnamese equivalents. Use `Item: Description \| Unit \| Quantity \| Unit price \| Amount \| Tax rate` for each line item, including empty positions. Enter ungrouped decimal amounts and use `YYYY-MM-DD` dates. |

The example PDF shows the supported text-based layout. [Download the sample PDF](../../register/static/register/smartledger-invoice-example.pdf)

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

Company owners manage roles, rename their company, and review join requests in **Company administration**. Company admins can manage access for eligible processors and viewers and see pending join requests in their own company. Processors upload, correct and create exports. Viewers can open their workspace records and download existing files.

Use a System Owner code to create a workspace. Each code can be used once within seven days. For an existing company, submit a join request using its name or a company invitation. Both paths require the Company Owner's approval in **Company administration → Join requests**. The applicant can sign in to see **In progress**. Approval assigns Processor by default or the role selected in the invitation.

Company Owners and Company Admins can open **Activity history** in **Company administration** to see changes for their company, including invitations, join decisions, role changes and account locks or unlocks. The workspace bell and sidebar badge show unread join requests for that company. Opening an alert opens the individual request and marks it as read for that administrator. **Mark all as read** clears the workspace badge for that account. Pending requests remain available in **Join requests**.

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

When a company stops using SmartLedger, open its name from **User administration**. The system owner can archive a company they do not belong to with a reason and confirmation. Archiving blocks workspace access, invitation redemption and file downloads. Standard member accounts are locked for sign-in and their sessions expire. System managers retain access to system administration. To restore the company, it must have an assigned company owner and enough slots for all existing members, including individually locked accounts. **Workspace access** shows the minimum limit and how many accounts will regain access. Save the new limit under **Member limit**, then restore the company. Active members can sign in again after restoration. Individually locked members still require **Unlock account**. Company records are retained, and archive and restore actions appear in the audit log.

**User administration** lists companies with their owners, member counts, and status. Open a company to see its members and active or locked account counts. Company and member lists show six records per page. The **Join requests** directory shows the company separately from the applicant and links to the request details. The System Owner can grant **Company admin** access to eligible members of any company. Company owners can grant it within their own company.

The bell in the header shows unread company code and join requests for system owners and system admins. Open an item to read it and go to its details, or choose **Mark all as read**. Read status is saved for each administrator. The request stays available in its queue until it is processed.

The request buttons show pending requests, including requests you have already read. On registration, enter the company name or paste an invitation code to see the company before filling in credentials. **Copy code** is available when generating either type of code.

The System Owner can set **Maximum members** on the company detail page. The default is two accounts including the Company Owner. Locked members still use a slot. When existing membership exceeds the limit, new approvals wait until the limit is increased or a slot becomes available. **Activity history** shows changes for the selected company, including names and limits before and after an update.

The system owner can permanently remove an archived company outside their own workspace. Review the data inventory and tick the final confirmation checkbox. If the company has documents, batches, exports, or saved comparisons, confirm that you backed up the data before proceeding to the final confirmation. After removal, standard member accounts are locked and listed under **Unassigned accounts**. The audit record remains available.

## Reconcile an external register

Select **Reconcile** after signing in. Download the template and fill it from a separate register, or use a workbook with the six required column labels in row 1. The template uses Vietnamese headers and the importer also recognizes the English headers from earlier versions. The app uses the `Invoices` sheet when present and otherwise reads the first sheet. Keep invoice identifiers as text and enter dates as Excel dates or ISO dates (`YYYY-MM-DD`). Use values in the six required columns because formula cells are flagged for review.

Choose an invoice date range and preview the SmartLedger documents for that period. Upload the same company's purchase register for the same dates. The comparison matches by seller tax code, invoice symbol, and invoice number, and reports missing entries, duplicate rows, and differences in invoice date, currency, or total.

Open **View details** to see matched values, the differing fields, or workbook cell references. Columns such as **Export date** and **Total Agency** appear in row details as workbook values without a comparison rule. **Reconciliation history** saves the result with the workbook name, sheet, and period. The source workbook is read for analysis and the result can be reopened without uploading it again. Filter the saved comparisons by filename or username, comparison dates, or result, with six results per page.

Back up the database, private originals and saved exports together. The startup script uses Windows local application data. Set `ACCOUNTING_DATA_DIR` to choose a different private location.

If storage reports a failure while removing an archived company, run `manage.py remove_company_files` with the application's database and storage settings to retry the queued file removals.
