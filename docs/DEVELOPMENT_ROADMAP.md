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

## Bản bàn giao trước Phase 2

Xem [bàn giao Phase 1](phase-1/HANDOVER.md) để tra phạm vi, giới hạn của bản hiện tại và checklist staging. [Hướng dẫn người dùng](phase-1/USER_GUIDE.md) đi từ đăng ký đến tải và đối chiếu Excel.

| Phần | Trạng thái bàn giao |
|---|---|
| Đăng ký và gia nhập | Công ty mới gửi yêu cầu cấp mã trên trang đăng ký. System Owner cấp mã gắn với công ty và tên đăng nhập. Company Owner duyệt thành viên gia nhập theo giới hạn của công ty. |
| Phân quyền và vòng đời công ty | Tách quyền hệ thống và quyền trong công ty. Khôi phục công ty cần đủ chỗ cho các thành viên hiện có. Tài khoản bị khóa riêng tiếp tục bị khóa cho đến khi được mở. |
| Lịch sử và thông báo | Có lịch sử quản trị theo công ty. Chuông báo yêu cầu chưa đọc theo tài khoản quản trị và phạm vi được cấp quyền. Mở thông báo hoặc đánh dấu đã đọc không làm thay đổi trạng thái duyệt. |
| Dữ liệu và phát hành | Khi cập nhật từ bản trước, chạy các migration `0010`–`0014`. Dùng PR vào `staging` và kiểm tra **Deployment evidence** trên commit được đề xuất trước khi nghiệm thu. |

## Ghi chú khảo sát cho phase sau

Khảo sát ngày 02/12/2026 tập trung vào quy trình hóa đơn đầu vào, đối chiếu và quản lý chi phí. Các đề xuất dưới đây để review sau khi hoàn tất chỉnh giao diện phase hiện tại.

| Nguồn tham khảo | Hướng áp dụng cho SmartLedger |
|---|---|
| [MISA AMIS Kế toán](https://helpact.misa.vn/kb/xu-ly-hang-loat-cac-hoa-don-chenh-lech-khi-doi-chieu-du-lieu-tren-to-khai-thue-voi-hoa-don-lay-ve-tu-tong-cuc-thue/) | Biến chênh lệch thành danh sách cần xử lý có trạng thái, ghi chú, người phụ trách và thao tác hàng loạt. |
| [1C:Finance & Accounting](https://1c.com.vn/vn/1c_finance_accounting) | Dùng danh mục nhà cung cấp, hợp đồng và mã chi phí để từ báo cáo truy về chứng từ. |
| [Smart Pro và NiBot](https://phanmemnangdong.com/) | Xem trước sheet và ánh xạ cột sổ mua hàng, lưu cấu hình theo công ty, chọn mẫu xuất tương thích với phần mềm đích. |
| [MISA SME cho xây lắp](https://sme.misa.vn/xay-lap/) và [nghiệp vụ giải chi tại ITL](https://itlvn.com/vi/career/itl-logistics-nhan-vien-giai-chi/) | Theo dõi chi phí theo công trình, hạng mục hoặc chuyến. Liên kết hóa đơn với phiếu nhập, nghiệm thu, booking hoặc bảng kê chuyến khi có dữ liệu. |

1. Ưu tiên ánh xạ cột Excel theo công ty và lưu trạng thái xử lý chênh lệch. Giữ số 0 đầu và hiển thị các cột chưa có quy tắc so sánh trong chi tiết.
2. Dựa trên mẫu pilot để chọn phân bổ theo công trình hoặc chuyến và thử một mẫu xuất vào đúng phiên bản phần mềm kế toán người dùng đang dùng.
3. Thử local với hai kế toán, mỗi người dùng một kỳ dữ liệu đã ẩn thông tin. Đo thời gian bàn giao, số dòng phải sửa và số chênh lệch phát hiện đúng.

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
