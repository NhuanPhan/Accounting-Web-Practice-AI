# Thiết kế kỹ thuật và kế hoạch kiểm thử

Tài liệu thiết kế kỹ thuật và điều kiện nghiệm thu pilot. Xem [bàn giao Phase 1](phase-1/HANDOVER.md) để biết phạm vi đã chạy.

## Cấu trúc dự án

| Vị trí | Vai trò hiện tại |
|---|---|
| `accounting/settings.py`, `accounting/urls.py` | Cấu hình môi trường, session, lưu trữ, cơ sở dữ liệu và định tuyến. |
| `register/models/`, `register/migrations/` | Dữ liệu chứng từ, quyền theo công ty, lịch sử và lược đồ. |
| `register/documents/`, `register/batches/`, `register/reporting/` | Đọc và chuẩn hóa chứng từ, xử lý theo lô, tính toán và lập workbook. |
| `register/reconciliation/` | Đọc một XLSX theo phạm vi kỳ, xác thực dòng và đối chiếu. |
| `register/*/views.py`, `register/*/forms.py`, `register/templates/` | Điều phối yêu cầu web, xác thực biểu mẫu và hiển thị kết quả. |
| `automation/`, `samples/` | Kiểm thử Django và Playwright với hóa đơn giả lập. |

Giao diện hiện dùng HTTP trả HTML hoặc tệp tải xuống. Thiết kế pilot mở rộng các endpoint theo phạm vi lô. Khi đến nhu cầu kết nối hệ thống khác, xác nhận đối tượng dùng API, phiên bản và cơ chế xác thực trước khi thêm API JSON.

## Hợp đồng HTTP hiện tại và thay đổi đề xuất

| Phương thức và đường dẫn | Đầu vào | Kết quả |
|---|---|---|
| `GET /login/`, `POST /login/`, `POST /logout/` | Tài khoản Django và biểu mẫu có CSRF cho POST. | Phiên đăng nhập hoặc lỗi đăng nhập. |
| `GET /` | Tìm kiếm `q`, trạng thái, khoảng ngày và trang. | Danh sách chứng từ trong công ty của người dùng. |
| `POST /imports/` | Multipart chứa `files`. Tối đa 20 XML và 2 MiB mỗi tệp. | Quay về sổ với kết quả lưu, bỏ qua do trùng hoặc lỗi tệp. |
| `GET /documents/<uuid>/`, `POST /documents/<uuid>/` | UUID. Khi sửa hoặc duyệt, gửi thông tin hóa đơn, dòng hàng, `revision`, `action` và lý do theo biểu mẫu. | Hiện dữ liệu và lịch sử. Khi thay đổi hợp lệ, ghi một phiên bản mới. Phát hiện phiên bản cũ hoặc khóa hóa đơn đã duyệt. |
| `GET /documents/<uuid>/original/` | UUID của chứng từ thuộc công ty. | Tải tệp gốc qua backend. |
| `POST /export/` | CSRF. Prototype lấy toàn bộ hóa đơn đã duyệt trong công ty. | XLSX gồm hóa đơn và dòng hàng, kèm bản ghi lần xuất. |
| `GET /reconcile/`, `POST /reconcile/` | Multipart với `start`, `end` và `workbook`. | Bảng số khớp, sai lệch, ngoại lệ từng dòng và số dòng nằm ngoài kỳ. |
| `GET /reconcile/template/` | Phiên đăng nhập và membership hợp lệ. | Workbook mẫu điền dữ liệu đối chiếu. |

Yêu cầu cần membership trả 403 khi tài khoản chưa có công ty. Tra cứu hồ sơ ngoài công ty trả 404 để tránh tiết lộ hồ sơ. Lỗi nghiệp vụ trên biểu mẫu hiện ngay tại trường hoặc dòng liên quan. Log kỹ thuật dùng mã lỗi, mã hồ sơ và thời lượng. Nội dung chứng từ nằm trong phạm vi truy cập của ứng dụng.

Đề xuất `POST /imports/` chuyển tới kết quả của lô vừa tải. `GET /batches/<uuid>/` hiển thị kết quả từng tệp, số bản ghi đủ điều kiện, các ngoại lệ và số tổng. `POST /batches/<uuid>/export/` tạo XLSX cho lô thuộc công ty sau khi kiểm tra điều kiện xuất. Khi cả lô chỉ có lỗi hoặc đang chờ xử lý, màn hình hiển thị nguyên nhân để người dùng xử lý trước.

## Quy tắc xử lý

| Bước | Hành vi thiết kế |
|---|---|
| Tiếp nhận và chuẩn hóa XML | Kiểm tra giới hạn, chặn DTD và thực thể ngoài, giữ byte nguồn. Gắn phiên bản đọc. Trường chuẩn hóa gồm khóa hóa đơn, ngày, bên bán và bên mua, tiền tệ, tổng tiền và dòng hàng. Gắn lỗi cho XML không đọc được, thiếu cấu trúc hoặc bản chưa hỗ trợ. |
| Kiểm tra kế toán | Phân biệt tệp trùng theo hash với khóa hóa đơn giống nhau. Prototype có cảnh báo cộng trước thuế và VAT với tổng ghi trên hóa đơn. MVP xác định dữ liệu đủ điều kiện xuất theo các kiểm tra đã chốt. Việc chốt công thức, VAT, chiết khấu, làm tròn, sai số và trường hợp cần xử lý cần ví dụ chuẩn do kế toán xác nhận. |
| Rà soát ngoại lệ | Hiện bản nguồn và bản đang sửa. Ghi người thực hiện, lý do và phiên bản. Sau thay đổi chạy lại kiểm tra. Nếu chỉnh sau khi xuất, giữ thông tin phiên bản đã dùng cho lần xuất trước. |
| Tổng hợp và tính toán | Chọn đúng bản ghi đủ điều kiện trong lô. Tổng ở cấp hóa đơn dùng mỗi hóa đơn một lần. Tính theo quy tắc đã xác nhận và ghi phiên bản quy tắc cùng kết quả. Chốt các nhóm tổng hợp, cách xử lý nhiều tiền tệ và chính sách xuất phần hợp lệ trước khi nghiệm thu. |
| Xuất Excel | Lưu lô, danh sách ID, phiên bản chứng từ, người xuất và phiên bản mẫu. Ghi định danh là văn bản và chỉ xuất công thức do mẫu đã xác nhận cung cấp. |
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
- Log sự kiện đăng nhập, xác nhận ngoại lệ, xuất và lỗi quan trọng theo phạm vi cần thiết. Lịch sử chỉnh sửa và danh sách dữ liệu đã xuất là nguồn kiểm tra nghiệp vụ. Xác nhận thời hạn giữ hồ sơ với người dùng trước khi bổ sung chức năng lưu trữ hoặc xóa.

## Kế hoạch kiểm thử

| Nhóm | Kịch bản cần có | Điều kiện đạt |
|---|---|---|
| Đọc và chuẩn hóa | XML đúng, lỗi, namespace, cấu trúc và phiên bản đại diện, nhiều dòng hàng, tệp trùng, mã có số 0 đầu, tiền và ngày thiếu. | Giá trị chuẩn hóa khớp dữ liệu chuẩn và có lỗi riêng từng tệp. |
| Quy tắc nghiệp vụ | Hóa đơn điều chỉnh hoặc thay thế, nhiều mức VAT, giá trị bằng 0, số âm và làm tròn khi các tình huống đó có trong bộ mẫu. | Mỗi ca có kết quả do kế toán xác nhận. Chênh lệch được ghi lại để rà soát. |
| Tích hợp và Excel | Một người đăng nhập → tải → hệ thống xử lý → tải Excel. Chạy lô hợp lệ, lô gồm tệp lỗi, hai lô riêng, lô có trùng và trường hợp sửa ngoại lệ. Kiểm thử nhiều dòng hàng và công thức đầu ra đã chốt. | Từng ô và số tổng quan trọng khớp workbook chuẩn. Tệp xuất chỉ gồm dữ liệu đủ điều kiện của lô đã chọn. Truy được về tệp và phiên bản. |
| Bảo mật và đồng thời | Hai công ty, hai phiên tải tệp, sửa cùng phiên bản, phạm vi lô và quyền xác nhận ngoại lệ, nhập XLSX có công thức, tải tệp quá giới hạn. | Phạm vi dữ liệu tách biệt. Phiên bản lỗi thời không ghi đè. Thông tin tài chính và thông tin đăng nhập nằm ngoài log. |
| Hiệu năng và phục hồi | Một lô điển hình, lô sát giới hạn, hai người thao tác cùng lúc, sao lưu và khôi phục DB kèm tệp gốc. | Ghi lại thời gian và dung lượng để so với ngưỡng pilot đã duyệt. Sau restore đối chiếu số hồ sơ, phiên bản, bản ghi xuất và hash. |

Danh mục ca hiện hành nằm trong [ma trận kiểm thử](../automation/COVERAGE.md). Hành vi kế toán mới cần fixture đối chiếu và thử nghiệm của người dùng trước khi nghiệm thu pilot.
