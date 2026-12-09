# Bộ thực hành SmartLedger Phase 2

Dùng một công ty thử, đặt mã số thuế của đơn vị là `0000000002` và chọn chế độ **Tự xác nhận**. Trong **Tổng hợp hóa đơn**, lọc ngày hóa đơn từ **25/11/2026 đến 30/11/2026**. Mở [hướng dẫn Word có ảnh từng bước](../../docs/phase-2/SmartLedger-User-Guide-Phase-2.docx).

| Tệp mẫu | Màn hình dùng | Kết quả kiểm tra |
|---|---|---|
| [01-mua-vao.xml](01-mua-vao.xml) | **Tải hóa đơn lên** | Hóa đơn mua `0000123`, tổng **110.000 VND**. Thử mở thông tin nguồn XML và tự xác nhận. |
| [02-mua-vao.pdf](02-mua-vao.pdf) | **Tải hóa đơn lên** | PDF có lớp chữ của hóa đơn mua `0000842`, tổng **275.000 VND**. Nguồn hiển thị trang và dòng. |
| [03-nhap-so-hoa-don.xlsx](03-nhap-so-hoa-don.xlsx) | **Nhập sổ hóa đơn Excel** | Chọn sheet `So thang 11`, dòng tiêu đề `2` và ghép cột `D · Mã nội bộ HĐ` vào **Số hóa đơn**. Dòng 3 và 4 là hóa đơn mua `0000411`, tổng **110.000 VND**. Dòng 5 là hóa đơn bán `0000412`, tổng **220.000 VND**. |
| [04-so-mua-hang-doi-chieu.xlsx](04-so-mua-hang-doi-chieu.xlsx) | **Lịch sử → Tệp Excel đã xuất → Đối chiếu bản xuất này** | Sau khi xuất sổ ba hóa đơn mua đã duyệt, tải tệp này lên. Hai hóa đơn khớp. Hóa đơn `0000123` có **115.000 VND** bên Excel, chênh **5.000 VND** so với SmartLedger. |
| [05-hoa-don-thay-the.xml](05-hoa-don-thay-the.xml) | **Tải hóa đơn lên** | Hóa đơn `0000124`, tổng **132.000 VND**, trỏ về hóa đơn gốc `0000123`. Mở phần tham chiếu để kiểm tra. Hóa đơn thay thế được giữ trong **Cần rà soát**. |

Sau khi xác nhận ba hóa đơn mua và một hóa đơn bán, báo cáo kỳ hiển thị **495.000 VND mua vào** và **220.000 VND bán ra**. Các tệp dùng dữ liệu giả lập để luyện thao tác.
