# Bàn giao SmartLedger Phase 1

Phase 1 phục vụ xử lý hóa đơn mua vào trong trình duyệt. Người dùng thử có thể đi từ đăng ký công ty đến Excel và đối chiếu. [Hướng dẫn nhanh](USER_GUIDE.md) · [Hướng dẫn Word có ảnh và bài thực hành](SmartLedger-User-Guide-Phase-1.docx)

## Phạm vi đã thực hiện

| Nghiệp vụ | Kết quả |
|---|---|
| Đăng ký và gia nhập | Trang xin mã mở riêng từ trang đăng ký và mở lại được sau khi gửi. Hỗ trợ cấp và sao chép mã công ty, kiểm tra trùng tên, tự điền công ty từ mã mời và duyệt gia nhập. |
| Tài liệu và lô | Hiển thị tên tệp đã chọn. Nhập XML, PDF có văn bản và Excel theo bố cục hỗ trợ. Lưu bản gốc, báo lỗi và trùng, rà soát chứng từ và xem lô bị ảnh hưởng trước khi xóa. |
| Tính toán và xuất Excel | Tổng hợp theo tiền tệ, nhà cung cấp và thuế. Kiểm tra hóa đơn và phân bổ chi phí. Xuất phần hợp lệ của lô có xác nhận và tải lại workbook từ lịch sử. |
| Đối chiếu | Xem trước hóa đơn, so với sổ Excel độc lập, mở chi tiết trường và dòng khác biệt, xem cột bổ sung và mở lại kết quả đã lưu. |
| Quản trị | Phân quyền hệ thống và công ty, đổi tên, giới hạn thành viên, lưu trữ, khôi phục và xóa công ty có xác nhận. Có nhật ký hệ thống và hoạt động theo công ty. |
| Trải nghiệm | Anh–Việt, giao diện sáng và tối, thông báo chưa đọc, bộ đếm yêu cầu chờ, tìm kiếm không dấu, lọc, sắp xếp và phân trang. |

## Dữ liệu và phạm vi phát triển tiếp

- Bản local dùng SQLite và lưu chứng từ gốc cùng workbook trong thư mục dữ liệu riêng. Sao lưu DB và tệp cùng một thời điểm. [Cấu hình triển khai](../DEPLOYMENT_GUIDE.md)
- Bản tái tổ chức giữ URL, app label `register` và lịch sử migration. Khi cập nhật từ phiên bản cũ, chạy `python manage.py migrate` theo quy trình chuẩn.
- System Owner hiện chia sẻ mã tạo công ty thủ công. Tự gửi qua email hoặc điện thoại thuộc phase sau.
- PDF scan cần OCR. Tích hợp hệ thống thuế, mở rộng bố cục nhà cung cấp và ánh xạ cột Excel theo công ty thuộc phase sau.
- Phase 1 tổng hợp riêng theo tiền tệ và giữ số thuế nguồn. Quy đổi ngoại tệ hoặc tính lại VAT cần công thức đã xác nhận và dữ liệu mẫu.

## Checklist staging

1. Kiểm tra **Deployment evidence** của commit đề xuất. Tra log và ảnh theo mã testcase. [Ma trận kiểm thử](../../automation/COVERAGE.md)
2. Dùng hai công ty thử và dữ liệu giả lập. Thử yêu cầu mã, duyệt gia nhập, tải lô hỗn hợp, xuất Excel, mở lại lịch sử và đối chiếu.
3. Kiểm tra quyền khác công ty, lưu trữ và khôi phục công ty thử. Đọc một thông báo rồi kiểm tra số yêu cầu chờ.
4. Trước pilot, xác nhận bố cục, phép tính và workbook đích với chứng từ đã ẩn thông tin. Diễn tập khôi phục DB cùng các tệp riêng.

Chủ repo review staging trước khi duyệt PR `staging` → `main`. [Quy trình phát hành](../DEPLOYMENT_GUIDE.md#release-checks)
