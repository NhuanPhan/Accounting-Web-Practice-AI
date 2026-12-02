# Roadmap triển khai

*Phase 6 · Tiến độ triển khai và nghiệm thu*

## Baseline

| Phần | Trạng thái |
|---|---|
| Luồng nhập theo lô đến xuất Excel | Chạy local với XML, PDF có văn bản theo bố cục hỗ trợ và Excel một hóa đơn theo mẫu. Lô hợp lệ xuất được ngay. Lô hỗn hợp hiển thị tệp cần xử lý và yêu cầu xác nhận khi xuất phần hợp lệ. |
| Đối chiếu và quản trị | Có xem trước nguồn, xem chi tiết chênh lệch và mở lại kết quả đã lưu. Có phân quyền, audit, lưu trữ, khôi phục và xóa công ty theo xác nhận. |
| Kiểm thử trước phát hành | Django và Playwright kiểm tra quy tắc, quyền, luồng trên trình duyệt và lô 20 XML. GitHub Actions cấu hình lưu log cùng ảnh chụp màn hình. |
| Nghiệm thu pilot | Cần thử trên chứng từ thực tế đã ẩn thông tin với hai người dùng và diễn tập khôi phục dữ liệu. Cấu hình triển khai web dùng chung đã được chuẩn bị. |

Các yêu cầu bổ sung cho bản hiện tại nằm trong [phạm vi MVP](PRD.md#yêu-cầu-bổ-sung-đã-chốt).

## Mốc thực hiện

Ước lượng tính theo ngày làm việc của một người phát triển và phụ thuộc vào lúc có mẫu, thời gian phản hồi và số biến thể chứng từ.

| Mốc | Mục tiêu và công việc | Phụ thuộc | Đầu ra, tiêu chí nghiệm thu và kiểm thử | Ước lượng |
|---|---|---|---|---|
| **Duyệt yêu cầu và thiết kế** | Soát phạm vi, mẫu sổ, cách xử lý ngoại lệ, quyền tài khoản và môi trường thử. | Tài liệu Phase 1–6, chủ quy trình và người dùng thử. | Yêu cầu, MVP, kiến trúc, DB và roadmap được xác nhận. Ghi quyết định còn mở và bộ ca nghiệm thu ưu tiên. | 0,5–1 ngày sau khi có phản hồi. |
| **Kiểm tra prototype với một kỳ mẫu** | Lập bản đồ XML và workbook đích từ 15–30 chứng từ đã ẩn thông tin. Dùng prototype để tìm chênh lệch về dữ liệu, điều kiện xử lý và đầu ra. | Có bộ mẫu, kết quả Excel chuẩn và quyết định nghiệp vụ đủ để kiểm tra. | Bảng dữ liệu đầu vào và đầu ra, danh sách lỗi theo mức ảnh hưởng và số đo thời gian hiện tại. Mọi chênh lệch được mô tả kèm nguồn. | 1–2 ngày. |
| **Hoàn thiện luồng tự động theo lô** | Thêm phạm vi lô và trạng thái đủ điều kiện. Điều chỉnh bộ đọc theo mẫu đã chốt, tổng hợp và tính toán tự động, xuất theo lô. Người dùng xử lý ngoại lệ khi phát sinh. | Các chênh lệch của kỳ mẫu, mẫu Excel, phép tính và điều kiện xuất đã chốt. | Một tài khoản tải được Excel từ lô hợp lệ mà không duyệt từng hóa đơn. Thử lô hỗn hợp, lô trùng và hai lô riêng. Các trường, tổng, số 0 đầu và lịch sử phiên bản khớp mẫu chuẩn. | 3–5 ngày. |
| **Pilot với hai tài khoản thử** | Chuẩn bị dữ liệu riêng, tài khoản và sao lưu. Chạy local hoặc triển khai demo từ xa theo lựa chọn đã chốt. | Bản MVP đạt kiểm thử và quyết định cách hai người truy cập. | Mỗi người đi hết luồng độc lập. Diễn tập khôi phục DB và bản gốc. Đo thời gian thao tác, số trường phải sửa và lỗi phát hiện so với quy trình cũ. | 1–3 ngày chuẩn bị, rồi thử trong một kỳ mẫu. |
| **Chọn phần mở rộng** | Chọn vấn đề có tần suất và chi phí xử lý cao nhất từ pilot. Đánh giá PDF/OCR, nhiều mẫu Excel, công trình hoặc logistics theo dữ liệu. | Có phản hồi của hai người và chỉ số pilot. | Quyết định mở rộng kèm mẫu đầu vào, tiêu chí đạt, ảnh hưởng tới chi phí, kiến trúc và kiểm thử. | 0,5–1 ngày để quyết định. |

## Điều kiện nghiệm thu pilot

Dùng các mục dưới đây để chốt mẫu nghiệp vụ và tiêu chí trước khi nghiệm thu với người dùng thử. [Thiết kế kỹ thuật và kiểm thử](TECHNICAL_DESIGN.md) ghi các kịch bản dùng để xác minh.

| Nội dung cần duyệt | Tài liệu | Trạng thái |
|---|---|---|
| Yêu cầu nghiệp vụ và người dùng | [PRD · Phase 1](PRD.md#phase-1--phân-tích-yêu-cầu) | Chờ duyệt |
| Phạm vi và tiêu chí nghiệm thu MVP | [PRD · Phase 2](PRD.md#phase-2--phạm-vi-mvp) | Chờ duyệt |
| Kiến trúc, bảo mật và triển khai | [Kiến trúc hệ thống](ARCHITECTURE.md) | Chờ duyệt |
| Dữ liệu, quan hệ và quy tắc toàn vẹn | [Thiết kế cơ sở dữ liệu](DATABASE_DESIGN.md) | Chờ duyệt |
| Thứ tự triển khai và mốc nghiệm thu | [Roadmap](DEVELOPMENT_ROADMAP.md#mốc-thực-hiện) | Chờ duyệt |

Khi duyệt, xác nhận workbook đích, quy tắc tổng hợp và tính toán, điều kiện xuất khi có tệp lỗi và cách người dùng thứ hai truy cập. Có thể gửi quyết định và các điểm cần chỉnh trước khi đính kèm bộ mẫu đã ẩn thông tin.
