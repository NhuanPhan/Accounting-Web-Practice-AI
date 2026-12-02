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

Playwright saves screenshots of the mixed batch, 20-invoice batch, Documents pagination, Excel history, reconciliation details, company controls, and desktop or mobile workflows. The log prints each screenshot name after capture. Set `SMARTLEDGER_TEST_EVIDENCE_DIR` to enable capture when running Playwright directly.

## Save deployment test evidence

```powershell
.\run-tests.ps1 -DeploymentEvidence -BrowserChannel msedge
```

Use this command before a release from Windows. With Playwright Chromium installed, omit `-BrowserChannel msedge`. On macOS or Linux, use `python -m tests.deployment_evidence` after installing the same test dependencies. Each run creates a separate directory under `.local-data/test-results/deploy/` with `execution.log`, `summary.json`, and the PNG screenshots. The summary records the commit, status, and each suite's exit code.

The runner executes both suites and exits with a failure if a suite fails or screenshots are missing. When a browser test fails with a page open, Playwright attempts to capture a `failed-*.png` before closing it. If the browser cannot start, use the execution log and summary to diagnose the failure.

In GitHub, open **Actions → Deployment evidence**, select a run, and download **smartledger-test-evidence** under **Artifacts**. Each artifact name includes the run ID and attempt. GitHub retains it for 30 days, including on failed test runs. If dependency setup fails before testing, the artifact contains the setup log and GitHub Actions shows the failed step. See the [deployment guide](DEPLOYMENT_GUIDE.md) to use this check as a release gate.

## Coverage

| Feature | Automated checks |
|---|---|
| Registration, login and profile | Registration and sign-in, Settings on desktop and mobile, profile updates, the dedicated password change screen and session continuity. Negative checks cover invalid email, wrong current password, mismatched passwords and expired invitations. |
| System user administration | Browser grant, revoke, lock and unlock flow. Negative checks cover unauthorized access, missing lock reason, locked-account sign-in, granting a locked account admin access and invalid company ownership transfers. The deployment evidence includes screenshots of the visible errors. |
| Company lifecycle | Owner-only archive, restore and permanent removal. Tests cover self-archive protection, required reason and confirmation, blocked member sign-in and lock/unlock actions while archived, restored account controls, backup confirmation for removal, and retained audit history. |
| Workspace permissions | Owner inviting and changing roles, viewer restrictions, download of a workspace's saved file, cross-company access returning 404, CSRF on upload. |
| Documents and imports | Browser upload of a mixed XML, PDF and XLSX batch, original file downloads, search and date/status filters, unsupported inputs, duplicates and partial-export confirmation. A synthetic batch of 20 XML invoices and 1,460 line items verifies upload and the four document pages. The browser logs elapsed time for this run. |
| Review and calculations | Corrections and stale revisions, validation warnings, decimal and identifier preservation, source totals by currency and supplier, blank source tax handling. |
| Excel export and History | Vietnamese workbook headers and expected data, saved downloads, tab-specific searching and filters, pagination that keeps the filters, and the ascending, descending and reset sort cycle. |
| Import cleanup | Owner-only document, batch and workbook deletion, confirmation and cancellation, CSRF and cross-company isolation, shared document protection, re-import, retained Excel snapshots and stale batch-impact confirmation. Browser evidence shows affected batches and desktop or mobile action menus. |
| Reconciliation | Preview of the selected invoices, missing records on both sides, matching and differing field details, extra Excel columns, invalid cells, and filtering and reopening saved results. |
| Responsive layout | Browser navigation and upload controls at a 390-pixel viewport, with a full-width Recent uploads strip that collapses without reserving extra space. |
| Utilities and appearance | Bilingual user guide, keyboard and single-section expansion, language selection, persistent Light and Dark themes, and Vietnamese uploads. |

These suites exercise currently supported input layouts. Tests for OCR, additional invoice layouts and a deployed environment will use separate fixtures when those capabilities are introduced.
