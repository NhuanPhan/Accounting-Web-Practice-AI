# SmartLedger

SmartLedger is a Django web application for importing supplier invoices, reviewing extracted values, calculating purchase totals, exporting Excel and reconciling a company's purchase register.

## Quick start

Install Python 3.11 or newer. On Windows, run from the repository root.

```powershell
.\run-local.ps1
```

The script installs the application in `.venv`, applies migrations and starts [SmartLedger on port 8000](http://127.0.0.1:8000/). Use `-Port 8001` if the default port is busy. [Local and hosted setup](docs/DEPLOYMENT_GUIDE.md)

## Phase 1

- [User guide](docs/phase-1/USER_GUIDE.md) for registration, invoices, Excel, reconciliation and company administration.
- [Illustrated Vietnamese user guide (Word)](docs/phase-1/SmartLedger-User-Guide-Phase-1.docx) with screenshots and a three-invoice practice exercise.
- [Handover](docs/phase-1/HANDOVER.md) for delivered workflows, current limits and staging checks.
- [Sample XML](samples/example-invoice.xml) and [sample text-based PDF](register/static/register/smartledger-invoice-example.pdf) for a local trial.

## Phase 2 review

- [Illustrated Phase 2 user guide (Word, Vietnamese)](docs/phase-2/SmartLedger-User-Guide-Phase-2.docx) follows a worked example from sign-in through approval, month-end totals and comparison. Use the [matching XML, PDF and Excel practice files](samples/phase-2/README.md).
- [Invoice expansion guide (Vietnamese)](docs/phase-2/INVOICE_EXPANSION.md) covers source fields, spreadsheet import, review and the period summary.

## Project structure

| Path | Purpose |
|---|---|
| `accounting/` | Django settings, URL routing and WSGI |
| `register/` | Feature modules, templates, models and migrations |
| `automation/` | Django and Playwright tests, test-only dependencies and evidence runner |
| `docs/` | Design, deployment and phase handover |

See the [architecture map](docs/ARCHITECTURE.md), [requirements](docs/PRD.md), [database design](docs/DATABASE_DESIGN.md), [technical design](docs/TECHNICAL_DESIGN.md), [roadmap](docs/DEVELOPMENT_ROADMAP.md) and [repository rules](CODEX_RULES.md).

## Test

Run `.\run-tests.ps1` for Django checks. The [automation guide](automation/README.md) covers Playwright, focused suites and test evidence. The [coverage matrix](automation/COVERAGE.md) maps cases to modules.
