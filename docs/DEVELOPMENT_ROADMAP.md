# Roadmap triển khai

*Phase 6 · Bản dự thảo để duyệt*

## Baseline

| Phần | Trạng thái |
|---|---|
| Nhập XML, lưu bản gốc, rà soát và xuất Excel | Có trên [nhánh prototype](https://github.com/NhuanPhan/Accounting-Web-Practice-AI/tree/codex/xml-purchase-register) ở commit `1b56948`. |
| Đối chiếu một workbook XLSX với hóa đơn đã duyệt | Có trong workspace ở commit `694d747`. Commit này cần xác thực Git khi đưa lên nhánh remote. |
| Chất lượng đã kiểm tra | Bộ 10 kiểm thử tự động chạy qua trên dữ liệu giả lập. Kết quả thử với chứng từ thực tế và hai người dùng được ghi ở mốc pilot. |

## Mốc thực hiện

Ước lượng tính theo ngày làm việc của một người phát triển và phụ thuộc vào lúc có mẫu, thời gian phản hồi và số biến thể chứng từ.

| Mốc | Mục tiêu và công việc | Phụ thuộc | Đầu ra, tiêu chí nghiệm thu và kiểm thử | Ước lượng |
|---|---|---|---|---|
| **Duyệt yêu cầu và thiết kế** | Soát phạm vi, mẫu sổ, cách xử lý ngoại lệ, quyền tài khoản và môi trường thử. | Tài liệu Phase 1–6, chủ quy trình và người dùng thử. | Yêu cầu, MVP, kiến trúc, DB và roadmap được xác nhận. Ghi quyết định còn mở và bộ ca nghiệm thu ưu tiên. | 0,5–1 ngày sau khi có phản hồi. |
| **Đối chiếu prototype với một kỳ mẫu** | Lập bản đồ XML và workbook đích. Chạy nhập, sửa, duyệt, xuất và đối chiếu trên 15–30 chứng từ đã ẩn thông tin. | Có bộ mẫu, kết quả Excel chuẩn và quyết định nghiệp vụ đủ để đối chiếu. | Bảng dữ liệu đầu vào/đầu ra, danh sách lỗi theo mức ảnh hưởng và số đo thời gian hiện tại. Mọi chênh lệch được mô tả kèm nguồn. | 1–2 ngày. |
| **Hoàn thiện đường đi MVP** | Chỉnh parser theo các mẫu đã duyệt, xuất theo kỳ, xử lý quyền hoặc trạng thái cần thiết. Thêm đối chiếu vào nghiệm thu nếu được chọn làm Must Have. | Các chênh lệch của kỳ mẫu và quy tắc xử lý đã chốt. | Bộ test tự động và workbook tái lập được. Các trường, tổng, số 0 đầu và lịch sử phiên bản khớp mẫu chuẩn. Kiểm thử tải đồng thời và phạm vi công ty. | 2–4 ngày. |
| **Pilot hai người dùng** | Chuẩn bị dữ liệu riêng, tài khoản và sao lưu. Chạy local hoặc triển khai demo từ xa theo lựa chọn đã duyệt. | Bản MVP đạt kiểm thử và quyết định cách hai người truy cập. | Hai người đi hết luồng. Diễn tập khôi phục DB và bản gốc. Đo thời gian thao tác, số trường phải sửa và lỗi phát hiện so với quy trình cũ. | 1–3 ngày chuẩn bị, rồi thử trong một kỳ mẫu. |
| **Chọn phần mở rộng** | Chọn vấn đề có tần suất và chi phí xử lý cao nhất từ pilot. Đánh giá PDF/OCR, nhiều mẫu Excel, công trình hoặc logistics theo dữ liệu. | Có phản hồi của hai người và chỉ số pilot. | Quyết định mở rộng kèm mẫu đầu vào, tiêu chí đạt, ảnh hưởng tới chi phí, kiến trúc và kiểm thử. | 0,5–1 ngày để quyết định. |

## Điều kiện mở Phase 7

Việc triển khai tiếp theo bắt đầu sau khi bạn duyệt năm mục dưới đây. [Thiết kế kỹ thuật và kiểm thử](TECHNICAL_DESIGN.md) hỗ trợ review các mục và làm căn cứ kiểm tra khi bắt đầu Phase 7.

| Nội dung cần duyệt | Tài liệu | Trạng thái |
|---|---|---|
| Yêu cầu nghiệp vụ và người dùng | [PRD · Phase 1](PRD.md#phase-1--phân-tích-yêu-cầu) | Chờ duyệt |
| Phạm vi và tiêu chí nghiệm thu MVP | [PRD · Phase 2](PRD.md#phase-2--phạm-vi-mvp) | Chờ duyệt |
| Kiến trúc, bảo mật và triển khai | [Kiến trúc hệ thống](ARCHITECTURE.md) | Chờ duyệt |
| Dữ liệu, quan hệ và quy tắc toàn vẹn | [Thiết kế cơ sở dữ liệu](DATABASE_DESIGN.md) | Chờ duyệt |
| Thứ tự triển khai và mốc nghiệm thu | [Roadmap](DEVELOPMENT_ROADMAP.md#mốc-thực-hiện) | Chờ duyệt |

Khi duyệt, xác nhận quy trình ưu tiên, workbook đích và cách người dùng thứ hai truy cập. Có thể gửi quyết định và các điểm cần chỉnh trước khi đính kèm bộ mẫu đã ẩn thông tin.
