# Thiết kế cơ sở dữ liệu

*Phase 4 · Bản dự thảo để duyệt*

## Mô hình vật lý hiện tại

```mermaid
erDiagram
    COMPANY ||--o{ MEMBERSHIP : groups
    USER ||--o| MEMBERSHIP : joins
    COMPANY ||--o{ DOCUMENT : owns
    USER o|--o{ DOCUMENT : uploads
    DOCUMENT ||--o{ REVIEW : has
    USER o|--o{ REVIEW : acts
    COMPANY ||--o{ EXPORT : owns
    USER o|--o{ EXPORT : generates
```

| Bảng | Cột chính và kiểu dữ liệu | Khóa và mục đích |
|---|---|---|
| `auth_user` | ID do Django quản lý, tên đăng nhập, mật khẩu dạng hash, cờ tài khoản và quyền. | PK `id`. Django quản lý tài khoản và xác thực. |
| `Company` | `id` bigint, `name` varchar(150), `archived_at` timestamp có thể rỗng và thiết lập tính toán. | PK `id`, unique `name`. Phạm vi sở hữu hồ sơ của pilot. |
| `Membership` | `id` bigint, `user_id`, `company_id`, `role`. | PK `id`, hai FK tới User và Company. `user_id` unique nên mỗi tài khoản tham gia tối đa một công ty. |
| `Document` | `id` UUID, `company_id`, `uploaded_by_id`, `uploaded_at` timestamp theo múi giờ, `filename` varchar(255), `original` khóa lưu trữ, `digest` char logic 64 ký tự, `status`, `error`, `schema_version`, `revision` nguyên không âm. Khóa hóa đơn và tên nhà cung cấp là varchar, `invoice_date` là date có thể rỗng, `extracted` và `reviewed` là JSON. | PK `id`, FK công ty và người tải, unique `(company_id, digest)`. Ràng buộc duy nhất có điều kiện cho khóa hóa đơn đã duyệt, gồm công ty, mã số thuế người bán, ký hiệu và số hóa đơn. |
| `Review` | `id` bigint, `document_id`, `actor_id`, `created_at` timestamp theo múi giờ, `note` varchar(500), `snapshot` JSON, `approved` boolean. | PK `id`, FK tới Document và User. Mỗi bản ghi lưu trạng thái hóa đơn sau một lần người dùng lưu hoặc duyệt. |
| `Export` | `id` bigint, công ty, lô, người xuất, thời điểm, phiên bản mẫu và tính toán, khóa lưu trữ workbook và danh sách ID cùng phiên bản hóa đơn. | Theo dõi dữ liệu được xuất và cung cấp bản Excel đã lưu. |
| `ReconciliationRun` | UUID, công ty, người thực hiện, kỳ hóa đơn, tên workbook, sheet, số khớp, số ngoại lệ và snapshot JSON. | Kết quả lưu theo công ty và mở lại được từ lịch sử. Workbook đầu vào được đọc khi chạy đối chiếu. |
| `PlatformAccess` | Tài khoản, vai trò hệ thống và phiên bản phiên đăng nhập. | Một bản ghi mỗi tài khoản. Cơ sở dữ liệu giới hạn một System Owner. |
| `PlatformAuditEvent` | Người thao tác, đối tượng, công ty, hành động, trước/sau, lý do và thời điểm. | Lưu tên người thao tác và đối tượng để giữ thông tin nhật ký khi bản ghi liên quan bị xóa. |
| `RemovedCompanyFile` | Tham chiếu công ty đã xóa, loại tệp và đường dẫn lưu trữ. | Hàng đợi xóa bản gốc và tệp Excel sau khi giao dịch cơ sở dữ liệu hoàn tất. |

`Export.documents` lưu tham chiếu theo phiên bản trong JSON. Bản gốc và Excel đã xuất nằm trong lưu trữ tệp riêng. Khi chạy local trên Windows, bản SQLite mặc định là `%LOCALAPPDATA%\AccountingWebPracticeAI\data\register.sqlite3`. Sao lưu cơ sở dữ liệu cùng tệp gốc và bản Excel đã lưu để có thể khôi phục đủ dữ liệu.

## Quy trình theo lô

| Thành phần | Thiết kế hiện tại |
|---|---|
| `UploadBatch` | Id UUID, công ty, người tải, thời điểm tạo và trạng thái tổng quát. Một lần gửi biểu mẫu tạo một lô. |
| `UploadBatchItem` | FK lô, vị trí trong lần tải, tên tệp, FK `Document` nếu tệp được lưu, trạng thái kiểm tra và mã lỗi khi có. Unique theo lô và vị trí. Bản ghi tệp trùng có thể tham chiếu bản gốc đã lưu để theo dõi mà vẫn giữ một bản theo hash. |
| Trạng thái đủ điều kiện xuất | Sau kiểm tra, bản ghi trong lô có trạng thái đủ điều kiện, cần xử lý hoặc lỗi. Sau khi sửa, hệ thống kiểm tra lại và ghi phiên bản. Ràng buộc chọn hóa đơn cho kết quả cần giữ điều kiện công ty, lô và chống cộng trùng theo quy tắc đã chốt. |
| `Export` | Lưu FK lô, phiên bản quy tắc tính và ID cùng phiên bản chứng từ được dùng. Workbook phản ánh lô đã chọn và điều kiện xuất tại thời điểm tạo. |

Các bảng lô tách lần tải của người dùng khỏi tệp gốc. Nhờ đó hệ thống có thể báo kết quả riêng từng tệp và giới hạn workbook theo lô, đồng thời giữ các lần tải và đầu ra cũ có thể đối chiếu.

## Quy tắc dữ liệu cho MVP

- Mã số thuế, ký hiệu và số hóa đơn dùng chuỗi để giữ số 0 đầu. Ngày hóa đơn là ngày chứng từ và phạm vi kỳ được đề xuất tính bao gồm cả hai ngày biên.
- Số tiền và số lượng lưu dạng chuỗi decimal trong snapshot hiện tại, kiểm tra bằng `Decimal`. Ghi nguyên giá trị nguồn trong tệp gốc. Giá trị tổng hợp và làm tròn dùng scale và quy tắc đã được kế toán xác nhận. Excel có thể lưu giá trị quá 15 chữ số có nghĩa dưới dạng văn bản để giữ độ chính xác.
- Công ty được suy ra từ session. Mọi thao tác đọc, tải tệp, sửa, xác nhận ngoại lệ và xuất phải lọc công ty trước khi tra ID. Cơ sở dữ liệu giữ ràng buộc khóa và quan hệ. Những truy vấn cần rà soát riêng gồm lô, tệp gốc, kết quả đối chiếu và đường dẫn tệp sinh ra.
- Ghi chỉnh sửa hoặc xác nhận ngoại lệ cùng bản snapshot và kiểm tra phiên bản trong một giao dịch. Hai lần sửa từ cùng phiên bản phải có một lần nhận thông báo tải lại. Khi lưu tệp thành công rồi ghi DB thất bại, thu hồi tệp mới và ghi sự kiện kỹ thuật.
- Khóa trùng nghiệp vụ hiện là bộ ba mã số thuế người bán, ký hiệu và số hóa đơn. Quyết định về hủy, thay thế hoặc điều chỉnh cần được duyệt cùng quy tắc duy nhất cho hóa đơn đang hiệu lực trước khi đổi ràng buộc.

## Chỉ mục, chuẩn hóa và phục hồi

Các FK, ràng buộc duy nhất theo hash và khóa hóa đơn đã duyệt đã hỗ trợ truy vấn chính. Đo query list và xuất theo kỳ trên lô đại diện trước khi thêm composite index đề xuất `(company_id, status, invoice_date)`. Lịch sử theo chứng từ có thể cần `(document_id, created_at)` khi số lần sửa tăng.

Khi báo cáo theo dòng hàng hoặc bổ sung nhiều nguồn, đề xuất tách `Invoice` và `InvoiceLine`. `Invoice` giữ khóa nghiệp vụ, ngày, bên bán, bên mua, tiền tệ và tổng, cùng FK hoặc bảng liên kết tới `Document`. `InvoiceLine` giữ FK hóa đơn, thứ tự, mô tả, đơn vị, số lượng, đơn giá, số chịu thuế, thuế và số tiền khi có. Dùng `NUMERIC` sau khi chốt precision và scale. Giữ snapshot đã duyệt và dùng migration có thể kiểm tra lại để chuyển dữ liệu. Thêm `(company_id, user_id)` unique và vai trò nếu một tài khoản cần vào nhiều công ty.

Sao lưu dữ liệu theo cặp cơ sở dữ liệu và tệp gốc. Lưu manifest ID tệp và hash để kiểm tra sau restore. Khi chuyển sang PostgreSQL hoặc object storage, đối chiếu số chứng từ, số phiên bản duyệt, số lần xuất và hash tệp trước khi đổi nơi chạy chính.
