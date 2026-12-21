# Phase 2A · Hóa đơn mua vào, duyệt và đối chiếu

Bản review Phase 2A dùng dữ liệu mẫu. Công ty xem số liệu nguồn, xác nhận phiên bản sử dụng và truy lại cả khi đã sửa hóa đơn ở lần sau. [Roadmap Phase 2](../DEVELOPMENT_ROADMAP.md).

## Mở cổng hóa đơn và thuế

Trong **Tổng quan** hoặc **Tài liệu**, mục **Cổng hóa đơn và thuế** nằm ngay trên **Tải hóa đơn lên**. Mỗi thẻ mở trang tương ứng trong tab mới.

- **Phát hành hóa đơn VNPT.** Mở trang VNPT Invoice để tra cứu thông tin dịch vụ và phát hành hóa đơn tại VNPT. Dùng đường dẫn đăng nhập do VNPT cấp riêng cho doanh nghiệp. [VNPT Invoice](https://vnpt-invoice.com.vn/) · [Hướng dẫn đăng nhập của VNPT](https://vnpt-invoice.com.vn/cau-hoi-thuong-gap/co-nhung-buoc-nao-de-su-dung-nhanh-chong-dich-vu-cua-hoa-don-dien-tu-vnpt-invoice-7)
- **Cổng Dịch vụ công Thuế.** Nộp và theo dõi hồ sơ thủ tục hành chính thuế. [Cổng Dịch vụ công Thuế](https://dichvucong.gdt.gov.vn/)
- **Cổng Hóa đơn điện tử của Cục Thuế.** Tra cứu hóa đơn mua vào và tải tệp XML gốc. [Cổng Hóa đơn điện tử](https://hoadondientu.gdt.gov.vn/)

## Tải XML từ Cổng Hóa đơn điện tử

1. Chọn thẻ **Cổng Hóa đơn điện tử của Cục Thuế**. Đăng nhập trên cổng, tra cứu hóa đơn mua vào và tải tệp XML gốc.
2. Quay lại tab SmartLedger, chọn các tệp XML vừa tải trong **Tải hóa đơn lên** và bấm **Xử lý tệp**.

## Thử luồng mua vào

1. Vào **Tổng quan → Tải hóa đơn lên**. Tệp mẫu có tiền trước thuế **100.000 VND**, VAT **10.000 VND** và tổng **110.000 VND**. Sau khi xử lý, bấm tên tệp trong kết quả lô. Phần nguồn hiển thị công ty, người nhập và thời điểm nhập. Tải lại cùng XML ở lô khác để kiểm tra chứng từ trong danh sách vẫn chỉ có một bản. [XML mẫu](../../samples/example-invoice.xml)
2. Mở hóa đơn trong **Chứng từ**. Kiểm tra dữ liệu gốc và cảnh báo. Nếu cần chỉnh, ghi lý do rồi lưu. Mỗi phiên bản và quyết định duyệt có nhật ký. Chênh lệch số trong XML được hiển thị để người dùng xử lý hoặc giải trình trước khi xác nhận.
3. Chủ công ty chọn chế độ tại **Cài đặt → Chế độ duyệt hóa đơn**. Với **Tự xác nhận**, người có quyền xử lý chọn **Xác nhận và khóa**. Với **Duyệt hai bước**, người lập chọn **Trình duyệt**. Chủ công ty tìm hóa đơn qua bộ lọc **Chờ duyệt** trong **Chứng từ**, kiểm tra rồi chọn **Duyệt và khóa**. Người duyệt phải khác người trình và người lưu số liệu của phiên bản đang duyệt.
4. Tải **Excel đối soát** từ kết quả lô để kiểm tra số liệu đang làm. Chọn **Xuất sổ hóa đơn đã duyệt** từ Tổng quan để lấy các phiên bản có quyết định hợp lệ. Workbook mới ghi loại bản xuất, công ty, khoảng ngày hóa đơn thực tế và tham chiếu phiên bản. Tệp xuất Phase 1 vẫn tải lại từ **Lịch sử → Tệp Excel đã xuất**.
5. Mở **Lịch sử → Tệp Excel đã xuất → Đối chiếu bản xuất này**, rồi tải sổ mua hàng của công ty. Hệ thống sử dụng đúng hóa đơn và ngày của bản xuất được chọn. Nếu dòng tương ứng trong sổ ngoài là **115.000 VND**, mở chi tiết để xem chênh lệch **5.000 VND**. Khi cần sửa hóa đơn đã khóa, mở phiên bản mới, ghi lý do và duyệt lại. Tệp **110.000 VND** đã lưu và các lần đối chiếu cũ vẫn tra được.

Workbook dùng cho xử lý và xác nhận nội bộ. Người phụ trách xem xét số liệu trước khi dùng cho ghi sổ, kê khai hoặc báo cáo tài chính.

## Nguồn đồng bộ đầu tiên

| Nguồn đã nêu | Kết quả xác minh |
|---|---|
| **VNPT** | Ưu tiên xác minh **VNPT Invoice Inbot**, sản phẩm quản lý hóa đơn đầu vào. VNPT công bố tính năng thu thập và tích hợp. Cần tài liệu đọc hóa đơn đầu vào, lấy XML gốc và quyền thử của công ty pilot trước khi triển khai kết nối. [VNPT Invoice Inbot](https://vnpt.vn/doanh-nghiep/san-pham-dich-vu/giai-phap-hoa-don-dien-tu-dau-vao-vnpt-invoice-inbot/) |
| **Cổng Hóa đơn điện tử của Cục Thuế** | Có luồng tra cứu hóa đơn mua vào dành cho doanh nghiệp. Dùng XML tải từ cổng để thử luồng nhập tay. Việc lấy tự động cần xác minh cơ chế tích hợp và quyền đọc được cấp riêng. [Hướng dẫn tra cứu của Cục Thuế](https://xaydungchinhsach.chinhphu.vn/huong-dan-nguoi-nop-thue-kiem-tra-hoa-don-nha-phan-phoi-da-xuat-119260402111222438.htm) |
| **Cổng Dịch vụ công Thuế** | Phục vụ nộp và theo dõi hồ sơ thủ tục hành chính thuế. Để tra cứu hóa đơn, dùng Cổng Hóa đơn điện tử. [Phân biệt các cổng thuế](https://xaydungchinhsach.chinhphu.vn/6-cong-thong-tin-dien-tu-cua-nganh-thue-giup-ke-khai-nop-thue-va-tra-cuu-thong-tin-thuan-loi-119260115095037532.htm) |

**Trạng thái đồng bộ 2A.3 là chờ tài liệu tích hợp và quyền thử.** Cần xác nhận nguồn cho một công ty, cách lọc theo kỳ, cách nhận tài liệu XML gốc, giới hạn truy cập và cơ chế cấp, đổi, thu hồi quyền. Khi nguồn sẵn sàng, nghiệm thu bằng lượt chạy theo lịch, mở hồ sơ có XML gốc rồi chạy lại và kiểm một hóa đơn chỉ được tổng hợp một lần.

## Cập nhật môi trường review

Áp dụng migration `0015_invoice_approval` trên cơ sở dữ liệu thử hoặc bản sao trước khi kiểm bằng dữ liệu được phép. Migration đặt chế độ mặc định là **Tự xác nhận**, giữ lịch sử Phase 1 và để các hồ sơ cũ ở trạng thái cần xác nhận theo luồng mới. Kiểm tra với tài khoản cá nhân và cặp người lập/chủ công ty. [Hướng dẫn chạy bộ kiểm thử](../TEST_AUTOMATION.md) · [Ma trận kiểm thử](../../automation/COVERAGE.md).
