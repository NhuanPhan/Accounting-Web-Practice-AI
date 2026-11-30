# SmartLedger test automation

The Django suite verifies business rules, permissions, and actual cells in generated workbooks. The Playwright suite drives the browser interface and downloads files from a running Django instance on a temporary loopback port. Both suites use synthetic invoices and isolated temporary data.

## Run on Windows

After installing the Python dependencies from `requirements.txt`, run the Django tests in PowerShell.

```powershell
.\run-tests.ps1
```

For the browser suite, install Node.js 22 or later and the test dependencies. Use Playwright Chromium or an installed Microsoft Edge.

```powershell
npm install
npx playwright install chromium
.\run-tests.ps1 -Browser
```

For an existing Edge installation, run `.\run-tests.ps1 -Browser -BrowserChannel msedge`. This uses Edge after `npm install` and skips the Chromium download. The runner uses the repo's Python virtual environment when present. You can pass `-PythonExecutable` for a different environment with the app dependencies.

On macOS or Linux, use `python manage.py test --settings=tests.settings`, then `npm run test:browser` after browser setup. Set `SMARTLEDGER_TEST_PYTHON` if the browser suite should use a different Python executable.

## Capture screenshots during a run

```powershell
.\run-tests.ps1 -Browser -BrowserChannel msedge -EvidenceDir .local-data/test-results/screenshots
```

Playwright saves screenshots of the mixed batch and totals, Excel history, excluded files in a partial export, reconciliation exceptions, the viewer's batch page, and the mobile documents page. The test log prints each screenshot name after capture. Set `SMARTLEDGER_TEST_EVIDENCE_DIR` to enable capture when running Playwright directly.

## Coverage

| Feature | Automated checks |
|---|---|
| Registration, login and profile | Browser registration and sign-in round trip, profile updates, password change and session continuity, invitation expiry and single-use redemption. |
| Workspace permissions | Owner inviting and changing roles, viewer restrictions, download of a workspace's saved file, cross-company access returning 404, CSRF on upload. |
| Documents and imports | Browser upload of a mixed XML, PDF and XLSX batch, original file downloads, search and date/status filters, unsupported inputs, duplicates and partial-export confirmation. |
| Review and calculations | Corrections and stale revisions, validation warnings, decimal and identifier preservation, source totals by currency and supplier, blank source tax handling. |
| Excel export and History | Expected workbook data and worksheets, export only from the selected batch, saved download byte-for-byte identical to the browser's original export. |
| Reconciliation | Browser display of missing records in either register, plus Django checks for mismatches, ambiguous keys, dates and invalid cells. |
| Responsive layout | Browser navigation and upload controls at a 390-pixel viewport. |

These suites exercise currently supported input layouts. Tests for OCR, additional invoice layouts and a deployed environment will use separate fixtures when those capabilities are introduced.
