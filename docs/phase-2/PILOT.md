# Phase 2B và 2E

## Một tài khoản làm việc ở nhiều công ty

1. Mở **Chuyển công ty**. Người dùng có nhiều công ty chọn công ty trước khi mở chứng từ.
2. Để xin gia nhập công ty khác, người dùng đã đăng nhập nhập mã mời tại **Gia nhập công ty**. Chủ công ty vào **Quản trị công ty → Yêu cầu gia nhập** để duyệt.
3. Mở A và B ở hai tab. Kiểm tra tên công ty, vai trò và chế độ duyệt ở thanh trên trước khi tải tệp hoặc xác nhận. URL theo tab giữ riêng ngữ cảnh công ty.
4. Khi quản trị viên công ty khóa một tư cách thành viên, kiểm tra A còn mở được và B bị từ chối. Khóa tài khoản ở trang hệ thống áp dụng trên toàn bộ tài khoản.

Migration `0020_workspace_memberships` giữ các tư cách thành viên và yêu cầu đang có. Sau khi đã có tài khoản ở nhiều công ty, muốn quay về schema cũ cần phục hồi bản sao trước migration.

## Diễn tập sao lưu và phục hồi local

Dừng các tiến trình ghi vào SQLite và thư mục tệp gốc trước khi sao lưu. Chọn hai đường dẫn mới dưới thư mục riêng ngoài Git.

```powershell
python manage.py local_snapshot backup C:/private/pilot-backup
python manage.py local_snapshot restore C:/private/pilot-backup C:/private/pilot-restored
$env:ACCOUNTING_DATA_DIR = 'C:/private/pilot-restored'
python manage.py migrate --check
python manage.py runserver 127.0.0.1:8014
```

Bản sao gồm database và tệp gốc. Lệnh kiểm tra SQLite, tham chiếu tệp và SHA-256. Lượt phục hồi chỉ tạo thư mục mới và yêu cầu đăng nhập lại. Dùng một hồ sơ đã duyệt, một bản Excel đã lưu và một lượt đối chiếu để kiểm tra các liên kết sau khi khôi phục.

## Bộ ca nghiệm thu pilot

| Ca | Kết quả cần xác nhận |
|---|---|
| Hai công ty dùng chung tài khoản | Tab A và B giữ đúng vai trò. URL hồ sơ của A dưới công ty B trả về lỗi. Khóa tư cách ở B vẫn giữ phiên A. |
| Hai chế độ duyệt | A cho người có quyền tự xác nhận. B yêu cầu người duyệt khác người trình. Sau khi duyệt, số mẫu trước thuế là 100.000 ₫, thuế 10.000 ₫, tổng 110.000 ₫. |
| Thử lại và phục hồi | Tải lại XML trùng chỉ giữ một hồ sơ. Bản sao thiếu tệp bị từ chối. Sau phục hồi, mở đúng XML, Excel và lịch sử đối chiếu bằng tài khoản đúng công ty. |
| Dữ liệu thật | Kế toán xác nhận bộ số kỳ vọng. Trên staging, diễn tập backup và restore cho PostgreSQL cùng kho tệp riêng nếu dùng hai dịch vụ này. |

Các đường dẫn cổng thuế và hóa đơn đã giữ luồng tải tệp thủ công. Đồng bộ tự động cần quyền và tài liệu kỹ thuật của nguồn. Hồ sơ pilot thật phải được xác nhận riêng trước khi mở cho người dùng. [Chuẩn bị triển khai](../DEPLOYMENT_GUIDE.md) · [Kiểm thử](../../automation/COVERAGE.md)
