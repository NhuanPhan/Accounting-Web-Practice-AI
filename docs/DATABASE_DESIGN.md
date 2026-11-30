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
| `Company` | `id` bigint, `name` varchar(150). | PK `id`, unique `name`. Phạm vi sở hữu hồ sơ của pilot. |
| `Membership` | `id` bigint, `user_id`, `company_id`. | PK `id`, hai FK tới User và Company. `user_id` unique theo mô hình hiện tại nên mỗi tài khoản có một công ty. |
| `Document` | `id` UUID, `company_id`, `uploaded_by_id`, `uploaded_at` timestamp theo múi giờ, `filename` varchar(255), `original` khóa lưu trữ, `digest` char logic 64 ký tự, `status`, `error`, `schema_version`, `revision` nguyên không âm. Khóa hóa đơn và tên nhà cung cấp là varchar, `invoice_date` là date có thể rỗng, `extracted` và `reviewed` là JSON. | PK `id`, FK công ty và người tải, unique `(company_id, digest)`. Ràng buộc duy nhất có điều kiện cho khóa hóa đơn đã duyệt, gồm công ty, mã số thuế người bán, ký hiệu và số hóa đơn. |
| `Review` | `id` bigint, `document_id`, `actor_id`, `created_at` timestamp theo múi giờ, `note` varchar(500), `snapshot` JSON, `approved` boolean. | PK `id`, FK tới Document và User. Mỗi bản ghi lưu trạng thái hóa đơn sau một lần người dùng lưu hoặc duyệt. |
| `Export` | `id` bigint, `company_id`, `actor_id`, `created_at` timestamp theo múi giờ, `template_version` varchar(30), `documents` JSON chứa ID và phiên bản đã xuất. | PK `id`, FK tới Company và User. Theo dõi dữ liệu được xuất và mẫu đã dùng. |

`Export.documents` lưu tham chiếu theo phiên bản trong JSON. Bản gốc nằm trong lưu trữ tệp theo công ty và UUID chứng từ. Kết quả đối chiếu XLSX hiện được trả ngay và tệp so sánh không được lưu vào mô hình.

## Quy tắc dữ liệu cho MVP

- Mã số thuế, ký hiệu và số hóa đơn dùng chuỗi để giữ số 0 đầu. Ngày hóa đơn là ngày chứng từ và phạm vi kỳ được đề xuất tính bao gồm cả hai ngày biên.
- Số tiền và số lượng lưu dạng chuỗi decimal trong snapshot hiện tại, kiểm tra bằng `Decimal`. Ghi nguyên giá trị nguồn trong tệp gốc. Giá trị tổng hợp và làm tròn dùng scale và quy tắc đã được kế toán xác nhận. Excel có thể lưu giá trị quá 15 chữ số có nghĩa dưới dạng văn bản để giữ độ chính xác.
- Công ty được suy ra từ session. Mọi thao tác đọc, tải tệp, sửa, duyệt và xuất phải lọc công ty trước khi tra ID. Cơ sở dữ liệu giữ ràng buộc khóa và quan hệ. Những truy vấn cần rà soát riêng gồm tệp gốc, kết quả đối chiếu và đường dẫn tệp sinh ra.
- Một lần duyệt khóa hoặc kiểm tra phiên bản chứng từ và ghi snapshot trong cùng giao dịch. Hai lần sửa từ cùng phiên bản phải có một lần nhận thông báo tải lại. Khi lưu tệp thành công rồi ghi DB thất bại, thu hồi tệp mới và ghi sự kiện kỹ thuật.
- Khóa trùng nghiệp vụ hiện là bộ ba mã số thuế người bán, ký hiệu và số hóa đơn. Quyết định về hủy, thay thế hoặc điều chỉnh cần được duyệt cùng quy tắc duy nhất cho hóa đơn đang hiệu lực trước khi đổi ràng buộc.

## Chỉ mục, chuẩn hóa và phục hồi

Các FK, ràng buộc duy nhất theo hash và khóa hóa đơn đã duyệt đã hỗ trợ truy vấn chính. Đo query list và xuất theo kỳ trên lô đại diện trước khi thêm composite index đề xuất `(company_id, status, invoice_date)`. Lịch sử theo chứng từ có thể cần `(document_id, created_at)` khi số lần sửa tăng.

Khi báo cáo theo dòng hàng hoặc bổ sung nhiều nguồn, đề xuất tách `Invoice` và `InvoiceLine`. `Invoice` giữ khóa nghiệp vụ, ngày, bên bán, bên mua, tiền tệ và tổng, cùng FK hoặc bảng liên kết tới `Document`. `InvoiceLine` giữ FK hóa đơn, thứ tự, mô tả, đơn vị, số lượng, đơn giá, số chịu thuế, thuế và số tiền khi có. Dùng `NUMERIC` sau khi chốt precision và scale. Giữ snapshot đã duyệt và dùng migration có thể kiểm tra lại để chuyển dữ liệu. Thêm `(company_id, user_id)` unique và vai trò nếu một tài khoản cần vào nhiều công ty.

Sao lưu dữ liệu theo cặp cơ sở dữ liệu và tệp gốc. Lưu manifest ID tệp và hash để kiểm tra sau restore. Khi chuyển sang PostgreSQL hoặc object storage, đối chiếu số chứng từ, số phiên bản duyệt, số lần xuất và hash tệp trước khi đổi nơi chạy chính.
