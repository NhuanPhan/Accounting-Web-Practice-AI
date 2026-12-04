# SmartLedger test automation

Django kiểm tra nghiệp vụ, quyền, dữ liệu và các ô Excel. Playwright điều khiển trình duyệt thật, mở Django trên cổng tạm và kiểm tra luồng người dùng. Cả hai dùng tệp giả lập và SQLite cách ly. Các gói Node nằm tại đây, nên môi trường chạy web chỉ cần dependencies Python.

## Thư mục

| Vị trí | Trách nhiệm |
|---|---|
| [django/](django/) | Test Django theo nghiệp vụ và fixture Python. |
| [browser/suites/](browser/suites/) | Test trình duyệt theo luồng với mã testcase ổn định. |
| [browser/](browser/) | Công cụ chạy trình duyệt, helper và fixture. |
| [settings.py](settings.py), [browser_server.py](browser_server.py) | Cấu hình và server kiểm thử dùng DB và media tạm. |
| [deployment_evidence.py](deployment_evidence.py) | Chạy hai bộ test và tổng hợp log, ảnh, trạng thái phát hành. |

## Chạy trên Windows

Từ root repo, cài dependencies ở `requirements.txt`. Chạy Django trước. Để thêm Playwright, cần Node.js 22 trở lên.

```powershell
.\run-tests.ps1
npm ci --prefix automation
npm exec --prefix automation -- playwright install chromium
.\run-tests.ps1 -Browser
```

Nếu dùng Microsoft Edge đã cài, bỏ bước tải Chromium rồi chạy `.\run-tests.ps1 -Browser -BrowserChannel msedge`. Dùng `-PythonExecutable` nếu Python có dependencies nằm ngoài `.venv`.

## Chạy theo module hoặc mã testcase

Chạy từ root repo. Nếu Python trong `.venv` chưa được kích hoạt, đặt `SMARTLEDGER_TEST_PYTHON` cho test trình duyệt.

```sh
python manage.py test automation.django --settings=automation.settings
python manage.py test automation.django.test_join_requests --settings=automation.settings
npm --prefix automation run test:browser
node --test automation/browser/suites/reconciliation.test.cjs
node --test --test-name-pattern "INV-06" automation/browser/suites/invoices.test.cjs
```

## Lưu log và ảnh trước phát hành

```powershell
.\run-tests.ps1 -DeploymentEvidence -BrowserChannel msedge
```

Với Chromium đã cài, bỏ `-BrowserChannel msedge`. Có thể chạy `python -m automation.deployment_evidence` trên Windows, macOS hoặc Linux. Kết quả nằm trong một thư mục riêng dưới `.local-data/test-results/deploy/`, gồm `execution.log`, `summary.json` và thư mục `screenshots/`. Bản tổng hợp ghi commit, cờ thay đổi local, kết quả từng suite và đường dẫn ảnh.

- Ảnh dùng mã testcase trong log. Ví dụ, tìm `INV-06--` để xem các ảnh của ca `INV-06`. Khi một ca lỗi còn trang đang mở, runner thử chụp `<ID>--failed-<số-trang>.png`.
- Để chụp ảnh ngoài lượt thu evidence, đặt `SMARTLEDGER_TEST_EVIDENCE_DIR` hoặc chạy `.\run-tests.ps1 -Browser -EvidenceDir .local-data/test-results/screenshots`.
- Trên GitHub, vào **Actions → Deployment evidence → Artifacts** rồi tải `smartledger-test-evidence-<run-id>-<attempt>`. Artifact lưu 30 ngày và chứa log cài đặt khi lỗi xảy ra trước khi chạy test.

[Danh mục testcase](COVERAGE.md) · [Quy tắc automation](RULES.md)
