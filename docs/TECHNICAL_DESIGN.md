# Thiết kế kỹ thuật và kế hoạch kiểm thử

*Phase 5 · Bản dự thảo để duyệt*

## Cấu trúc dự án

| Vị trí | Vai trò hiện tại |
|---|---|
| `accounting/settings.py`, `accounting/urls.py` | Cấu hình môi trường, session, lưu trữ, cơ sở dữ liệu và định tuyến. |
| `register/models.py`, `register/migrations/` | Dữ liệu chứng từ, quyền theo công ty, lịch sử và lược đồ. |
| `register/invoices.py`, `register/processing.py` | Đọc XML, chuẩn hóa, kiểm tra, lưu bản gốc và lập workbook. |
| `register/reconciliation.py` | Đọc một XLSX theo phạm vi kỳ, xác thực dòng và đối chiếu. |
| `register/views.py`, `register/forms.py`, `register/templates/` | Điều phối yêu cầu web, xác thực biểu mẫu và hiển thị kết quả. |
| `register/tests.py`, `samples/` | Kiểm thử tích hợp và hóa đơn XML giả lập. |

Giao diện hiện dùng HTTP trả HTML hoặc tệp tải xuống. Thiết kế pilot giữ các endpoint này. Khi đến nhu cầu kết nối hệ thống khác, xác nhận đối tượng dùng API, phiên bản và cơ chế xác thực trước khi thêm API JSON.

## Hợp đồng HTTP

| Phương thức và đường dẫn | Đầu vào | Kết quả |
|---|---|---|
| `GET /login/`, `POST /login/`, `POST /logout/` | Tài khoản Django và biểu mẫu có CSRF cho POST. | Phiên đăng nhập hoặc lỗi đăng nhập. |
| `GET /` | Tìm kiếm `q`, trạng thái, khoảng ngày và trang. | Danh sách chứng từ trong công ty của người dùng. |
| `POST /imports/` | Multipart chứa `files`. Tối đa 20 XML và 2 MiB mỗi tệp. | Quay về sổ với kết quả lưu, bỏ qua do trùng hoặc lỗi tệp. |
| `GET /documents/<uuid>/`, `POST /documents/<uuid>/` | UUID. Khi sửa hoặc duyệt, gửi thông tin hóa đơn, dòng hàng, `revision`, `action` và lý do theo biểu mẫu. | Hiện dữ liệu và lịch sử. Khi thay đổi hợp lệ, ghi một phiên bản mới. Phát hiện phiên bản cũ hoặc khóa hóa đơn đã duyệt. |
| `GET /documents/<uuid>/original/` | UUID của chứng từ thuộc công ty. | Tải tệp gốc qua backend. |
| `POST /export/` | CSRF. Prototype lấy toàn bộ hóa đơn đã duyệt trong công ty. | XLSX gồm hóa đơn và dòng hàng, kèm bản ghi lần xuất. Đề xuất thêm `from` và `to` bao gồm hai ngày biên khi chốt yêu cầu kỳ. |
| `GET /reconcile/`, `POST /reconcile/` | Multipart với `start`, `end` và `workbook`. | Bảng số khớp, sai lệch, ngoại lệ từng dòng và số dòng nằm ngoài kỳ. |
| `GET /reconcile/template/` | Phiên đăng nhập và membership hợp lệ. | Workbook mẫu điền dữ liệu đối chiếu. |

Yêu cầu cần membership trả 403 khi tài khoản chưa có công ty. Tra cứu hồ sơ ngoài công ty trả 404 để tránh tiết lộ hồ sơ. Lỗi nghiệp vụ trên biểu mẫu hiện ngay tại trường hoặc dòng liên quan. Log kỹ thuật dùng mã lỗi, mã hồ sơ và thời lượng. Nội dung chứng từ nằm trong phạm vi truy cập của ứng dụng.

## Quy tắc xử lý

| Bước | Hành vi thiết kế |
|---|---|
| Tiếp nhận và chuẩn hóa XML | Kiểm tra giới hạn, chặn DTD và thực thể ngoài, giữ byte nguồn. Gắn phiên bản đọc. Trường chuẩn hóa gồm khóa hóa đơn, ngày, bên bán và bên mua, tiền tệ, tổng tiền và dòng hàng. Gắn lỗi cho XML không đọc được, thiếu cấu trúc hoặc bản chưa hỗ trợ. |
| Kiểm tra kế toán | Phân biệt tệp trùng theo hash với khóa hóa đơn giống nhau. Prototype có cảnh báo cộng trước thuế và VAT với tổng ghi trên hóa đơn. Việc chốt công thức, VAT, chiết khấu, làm tròn, sai số và chính sách chặn duyệt cần ví dụ chuẩn do kế toán xác nhận. |
| Rà soát | Hiện bản nguồn và bản đang sửa. Ghi người thực hiện, lý do và phiên bản. Khóa bản đã duyệt trong pilot. Tình huống chỉnh sau duyệt cần luồng phiên bản hóa, với dấu vết về bản đã xuất. |
| Xuất Excel | Lấy đúng dữ liệu đã duyệt theo phạm vi yêu cầu và lưu danh sách ID, phiên bản, kỳ, người xuất và phiên bản mẫu khi chức năng theo kỳ được thêm. Ghi định danh là văn bản và chỉ xuất công thức do mẫu đã duyệt cung cấp. |
| Đối chiếu | Đọc sheet `Invoices` hoặc sheet dữ liệu thứ nhất. Dùng sáu cột đã biết, định danh dạng text, ngày ISO hoặc kiểu ngày Excel, số tiền dạng decimal. Báo dữ liệu trùng, khóa lỗi và khác ngày, tiền tệ, tổng. Dùng giá trị đã nhập từ sổ. Công thức trong cột so sánh được đánh dấu để người dùng sửa. |
| Kiểm tra giới hạn | Prototype đối chiếu tối đa 1.000 dòng và 1.000 hóa đơn đã duyệt mỗi kỳ, tệp 2 MiB và dữ liệu XLSX sau giải nén tối đa 20 MiB. Kiểm thử dung lượng, số mục ZIP và hành vi tại ngưỡng trước khi tăng giới hạn. |

### Ánh xạ XML đang dùng trong prototype

Các đường dẫn dưới đây tính từ `DLHDon`. Dùng bảng này để xác nhận trường nguồn trên từng mẫu, sau đó điền tên sheet và cột của workbook chuẩn.

| Trường nghiệp vụ | Vị trí XML hiện đọc |
|---|---|
| Phiên bản, ký hiệu, số, ngày lập, tiền tệ | `TTChung` với các trường `PBan`, `KHHDon`, `SHDon`, `NLap`, `DVTTe` |
| Tên và mã số thuế người bán | `NDHDon/NBan` với các trường `Ten` và `MST` |
| Tên và mã số thuế người mua | `NDHDon/NMua` với các trường `Ten` và `MST` |
| Tiền trước thuế, tiền thuế và tổng thanh toán cấp hóa đơn | `NDHDon/TToan` với các trường `TgTCThue`, `TgTThue`, `TgTTTBSo` |
| Mô tả, đơn vị tính, số lượng, đơn giá, thành tiền và thuế suất dòng hàng | `NDHDon/DSHHDVu/HHDVu` với các trường `THHDVu`, `DVTinh`, `SLuong`, `DGia`, `ThTien`, `TSuat` |

## Kiểm soát khi chạy pilot

- Dùng HTTPS và tắt Django debug trong môi trường dùng chung. Lưu secret ngoài Git và giới hạn hostname. Thiết lập quyền lưu trữ riêng, bảo vệ mọi lượt tải và giữ nguyên bản gốc.
- Tách lỗi dữ liệu có thể sửa, lỗi định dạng và lỗi hạ tầng. Khi một tệp lỗi, ghi trạng thái cho riêng tệp đó. Khi hai người chỉnh cùng phiên bản, báo tải lại để tránh ghi đè.
- Log sự kiện đăng nhập, thao tác duyệt, xuất và lỗi quan trọng theo phạm vi cần thiết. Lịch sử duyệt và danh sách dữ liệu đã xuất là nguồn kiểm tra nghiệp vụ. Xác nhận thời hạn giữ hồ sơ với người dùng trước khi bổ sung chức năng lưu trữ hoặc xóa.

## Kế hoạch kiểm thử

| Nhóm | Kịch bản cần có | Điều kiện đạt |
|---|---|---|
| Đọc và chuẩn hóa | XML đúng, lỗi, namespace, cấu trúc và phiên bản đại diện, nhiều dòng hàng, tệp trùng, mã có số 0 đầu, tiền và ngày thiếu. | Giá trị chuẩn hóa khớp dữ liệu chuẩn và có lỗi riêng từng tệp. |
| Quy tắc nghiệp vụ | Hóa đơn điều chỉnh hoặc thay thế, nhiều mức VAT, giá trị bằng 0, số âm và làm tròn khi các tình huống đó có trong bộ mẫu. | Mỗi ca có kết quả do kế toán xác nhận. Chênh lệch được ghi lại để rà soát. |
| Tích hợp và Excel | Tải → sửa → duyệt → xuất theo kỳ. Workbook nhiều sheet, kiểu dữ liệu từng cột, công thức và định dạng cần giữ. Đối chiếu thiếu mỗi bên, trùng, sai tổng và dòng hỏng. | Từng ô và tổng quan trọng khớp workbook chuẩn. Truy được về tệp và phiên bản đã duyệt. |
| Bảo mật và đồng thời | Hai công ty, hai phiên tải tệp, sửa cùng phiên bản, quyền phê duyệt, thay đổi trạng thái, nhập XLSX có công thức, tải tệp quá giới hạn. | Phạm vi dữ liệu tách biệt. Phiên bản lỗi thời không ghi đè. Thông tin tài chính và thông tin đăng nhập nằm ngoài log. |
| Hiệu năng và phục hồi | Một lô điển hình, lô sát giới hạn, hai người thao tác cùng lúc, sao lưu và khôi phục DB kèm tệp gốc. | Ghi lại thời gian và dung lượng để so với ngưỡng pilot đã duyệt. Sau restore đối chiếu số hồ sơ, phiên bản, bản ghi xuất và hash. |

Baseline hiện tại có 10 kiểm thử tích hợp đạt với dữ liệu giả lập. Khi duyệt các bước tiếp theo, hành vi kế toán cần fixture đối chiếu và thử nghiệm của người dùng trước khi đánh dấu đạt.
