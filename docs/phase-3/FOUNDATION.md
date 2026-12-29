# Bắt đầu Phase 3A và 3B

## 3A. Danh mục và chứng từ nội bộ

1. Vào **Mua hàng và bán hàng**. Tạo đối tác với vai trò nhà cung cấp, khách hàng hoặc cả hai. Tạo dịch vụ và nhóm chi phí trong công ty đang mở.
2. Chọn **Tạo chứng từ mua**. Chọn hóa đơn mua đang có phiên bản được duyệt, nhà cung cấp có mã số thuế khớp và nhóm chi phí. SmartLedger lấy tiền từ bản duyệt nguồn. Một hóa đơn chỉ có một chứng từ mua đang sử dụng, kể cả khi tệp nguồn đã được nhập lại.
3. Chọn **Tạo chứng từ bán dịch vụ** để lập chứng từ nội bộ. Nhập số lượng, đơn giá và thuế suất đã được xác định. Hệ thống tính bằng VND và xem được kết quả trước khi xác nhận.
4. Duyệt theo chế độ của công ty. Dùng bộ lọc kỳ và loại chứng từ để kiểm tra tổng theo đối tác và tải sổ nội bộ. Chứng từ giữ bản chụp tên và mã danh mục lúc tạo.

## 3B. Ghi sổ khoản mua dịch vụ

1. Chủ công ty mở **Sổ cái** và thiết lập tài khoản, kỳ kế toán. Kỳ mới phải có ngày hợp lệ và không chồng lên kỳ khác.
2. Chọn một chứng từ mua VND đã duyệt còn khớp hóa đơn nguồn. Chọn tài khoản Nợ, Có và tài khoản thuế riêng khi hóa đơn có thuế. Kiểm tra bút toán nháp.
3. Chủ công ty ghi sổ. Với bộ mẫu 100.000 ₫ trước thuế và 10.000 ₫ thuế, tổng Nợ và tổng Có đều phải bằng 110.000 ₫. Mở báo cáo kỳ hoặc từng tài khoản để truy về bút toán nguồn.
4. Khi cần sửa một bút toán đã ghi, tạo bút toán đảo có lý do trong một kỳ đang mở. Tài khoản và số tiền của bút toán gốc vẫn truy được.

Chủ của công ty đang mở thực hiện các thao tác ghi sổ, hủy nháp và đảo bút toán. Khi bản chạy local báo SQLite đang bận, quay lại biểu mẫu rồi thử lại.

Đợt này triển khai giao dịch dịch vụ, báo cáo nội bộ và ghi sổ mua bằng VND. Danh mục giá theo nhà cung cấp, số dư đầu kỳ, ghi sổ bán, thanh toán và ngoại tệ cần thêm các ca nghiệp vụ riêng. Sử dụng bài mẫu trong công ty thử trước khi cấu hình quy tắc kế toán của doanh nghiệp.

[Cấu trúc và ranh giới dữ liệu](../ARCHITECTURE.md) · [Diễn tập Phase 2E](../phase-2/PILOT.md) · [Bộ kiểm thử](../../automation/COVERAGE.md)
