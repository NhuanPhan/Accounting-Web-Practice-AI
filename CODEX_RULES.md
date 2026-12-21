# SmartLedger · Quy tắc làm việc với Codex

## Phạm vi

Áp dụng cho `NhuanPhan/Accounting-Web-Practice-AI`. Repo chứa ứng dụng Django và framework automation riêng trong `automation/`. Xem [yêu cầu MVP](docs/PRD.md), [kiến trúc hệ thống](docs/ARCHITECTURE.md) và [quy tắc automation](automation/RULES.md) khi sửa luồng liên quan.

## Nhánh Git và phát hành

- Dùng `origin/staging` làm nhánh gốc cho công việc mới. Cập nhật và xác minh nhánh gốc trước khi tạo nhánh `codex/<mo-ta-ngan>`, ví dụ `codex/fix-document-pagination`. Nếu thay đổi phụ thuộc vào một PR đang mở, ghi rõ quan hệ và thứ tự merge trong PR.
- Commit trên nhánh làm việc với thông điệp mô tả kết quả thay đổi. Giữ diff trong phạm vi yêu cầu và bảo toàn các chỉnh sửa đang có của người dùng.
- Mở PR từ nhánh làm việc vào `staging`. Review mã, kiểm tra **Deployment evidence** rồi thử các luồng bị ảnh hưởng trên bản staging. Sau khi xác nhận kết quả, mở PR `staging` → `main`.
- Chỉ tài khoản GitHub `NhuanPhan` merge PR vào `staging` hoặc `main`. GitHub chặn push trực tiếp, force push và xóa hai nhánh này. Xem [hướng dẫn phát hành](docs/DEPLOYMENT_GUIDE.md#release-checks).

## Mã nguồn và dữ liệu

- Đặt nghiệp vụ vào mô-đun tương ứng. `documents/` và `batches/` xử lý chứng từ và lô. `reporting/` và `excel/` xử lý tính toán và workbook. `reconciliation/` xử lý đối chiếu. `workspace/` và `administration/` xử lý tài khoản và quyền.
- Bắt đầu từ URL và view của mô-đun. Đặt kiểm tra dữ liệu biểu mẫu trong form, quy tắc dùng lại trong dịch vụ và ràng buộc dữ liệu trong model. Đặt template và JavaScript cạnh nhóm giao diện cùng nghiệp vụ. Dùng `components/` cho phần dùng chung.
- Tận dụng hàm và mẫu giao diện dùng chung. Theo quy ước của mã hiện tại, dùng `snake_case` cho hàm và biến Python, `PascalCase` cho lớp. Giữ route và dữ liệu cũ tương thích khi có thể. Tạo migration khi đổi schema.
- Kiểm tra quyền phía máy chủ và lọc theo công ty trước khi đọc, sửa, xóa hoặc tải dữ liệu. Giữ tệp gốc và khả năng truy từ kết quả về chứng từ. Giữ số 0 đầu của mã định danh và dùng `Decimal` khi tính tiền.
- Cập nhật cả English và Tiếng Việt khi đổi chữ trên giao diện. Tiêu đề cột trong Excel xuất ra dùng tiếng Việt. Cập nhật hướng dẫn hoặc PRD khi thay đổi cách dùng hoặc quy tắc nghiệp vụ.
- Dùng dữ liệu giả lập cho test và ảnh minh chứng. Giữ token, `.env`, cơ sở dữ liệu, bản sao lưu và chứng từ người dùng ngoài Git. Bản local chạy bằng SQLite và công cụ miễn phí.
- Khi thay đổi cách dùng, cập nhật hướng dẫn người dùng và mục bàn giao của phase liên quan. Khi thêm hoặc đổi testcase, cập nhật ma trận coverage trong `automation/`.

## Kiểm tra trước khi bàn giao

| Khi thay đổi | Kiểm tra cần chạy |
|---|---|
| Mọi thay đổi | Đọc lại diff và chạy `git diff --check`. Với tài liệu, kiểm tra liên kết và lệnh hướng dẫn. |
| Nghiệp vụ hoặc phân quyền | Chạy test Django liên quan. Kiểm tra ca thành công và ca lỗi tương ứng, gồm truy cập khác công ty khi chạm đến quyền hoặc phạm vi dữ liệu. |
| Giao diện hoặc luồng người dùng | Chạy Playwright liên quan. Kiểm tra thao tác thực tế và thông báo lỗi khi có. |
| Schema | Kiểm tra migration và chạy test trên cơ sở dữ liệu thử. |
| Bàn giao bản build ứng dụng | Chạy cả Django và Playwright, lưu log và ảnh qua **Deployment evidence**. |

Trên Windows, dùng `.\run-tests.ps1` cho Django hoặc `.\run-tests.ps1 -Browser` để chạy thêm Playwright. Dùng `.\run-tests.ps1 -DeploymentEvidence` để lưu log và ảnh. Xem [hướng dẫn kiểm thử](docs/TEST_AUTOMATION.md) để dùng Edge hoặc chạy trực tiếp.

## Pull Request và bàn giao

- **Summary** ghi vấn đề, kết quả và mô-đun chính đã sửa.
- **Testing** ghi ca đã chạy, kết quả và link GitHub Actions hoặc minh chứng.
- **Handoff** ghi migration, thay đổi cấu hình, phụ thuộc giữa các PR và điểm cần kiểm tra trên staging, nếu có.

## Bàn giao sau mỗi lần build ứng dụng

- **Web preview.** Khởi chạy bản dev trên nhánh bàn giao, xác minh URL mở được và gửi link trực tiếp. Mở Web Preview khi công cụ hỗ trợ. Ghi môi trường và bộ dữ liệu đang dùng để review.
- **Automation.** Ghi số ca đạt trên tổng số ca Django và Playwright, số ảnh, số ca Playwright có ảnh trên tổng số ca Playwright. Gắn link `summary.json`, `execution.log` và ảnh minh chứng hoặc thư mục `screenshots/` của lượt Deployment Evidence.
- **Trạng thái bàn giao.** Ghi nhánh, commit đã kiểm thử và những phần cần review trước mốc tiếp theo. Nếu web chưa mở được, test chưa chạy, chưa đạt hoặc thiếu ảnh, ghi rõ phần còn thiếu và lý do.
