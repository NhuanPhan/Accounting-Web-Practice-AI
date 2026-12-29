# SmartLedger · Ma trận kiểm thử

[Cách chạy và tải evidence](README.md) · [Quy tắc thêm ca](RULES.md)

## Django

Chạy từng module bằng `python manage.py test automation.django.<module> --settings=automation.settings`. Bộ hiện tại có **192 ca** trong **31 suite** thuộc **8 module**.

| Suite | Số ca | Luồng và hồi quy được kiểm tra |
|---|---:|---|
| [approval](django/documents/test_approval.py) | 9 | Tự xác nhận, hai bước, tách người lập và người duyệt, chính sách đang chờ, yêu cầu cũ, sửa phiên bản đã khóa, dữ liệu bắt buộc, quyền thiết lập và nhập lại bản đã loại. |
| [batches](django/batches/test_batches.py) | 5 | Nhập hỗn hợp, trạng thái từng tệp, hành vi lô trùng và xuất lô. |
| [cleanup](django/documents/test_cleanup.py) | 3 | Xóa và nhập lại, ảnh hưởng đến lô dùng chung, quyền và xác nhận hết hạn. |
| [company_activity](django/workspace/test_company_activity.py) | 2 | Hoạt động do thao tác thành viên tạo ra và phạm vi công ty. |
| [company_archive](django/administration/test_company_archive.py) | 6 | Quyền archive, tự archive, lý do và xác nhận, khóa truy cập và điều kiện restore. |
| [company_provisioning](django/administration/test_company_provisioning.py) | 3 | Mở lại biểu mẫu sau khi gửi, cấp mã công ty, email liên hệ, mã sai hoặc không hợp lệ và phạm vi quyền. |
| [company_removal](django/administration/test_company_removal.py) | 2 | Xác nhận xóa vĩnh viễn, sao lưu, thu hồi tệp và lưu audit. |
| [company_roles](django/workspace/test_company_roles.py) | 2 | Phạm vi cấp Company Admin và quyền quản lý thành viên. |
| [multiple workspaces](django/workspace/test_multiple_workspaces.py) | 6 | URL giữ công ty theo tab, vai trò và chế độ duyệt theo công ty, hồ sơ khác công ty, khóa thành viên, mời tài khoản đang dùng và lỗi mã mời. |
| [workspace administration](django/administration/test_workspace_admin.py) | 3 | Bảo vệ chủ công ty cuối, giữ công ty còn lại khi xóa một công ty và hiển thị yêu cầu gia nhập từ tài khoản hiện có. |
| [local snapshot](django/administration/test_local_snapshot.py) | 3 | Khôi phục SQLite và tệp, buộc đăng nhập lại, chặn tệp sai hash, thiếu tệp và đích đã tồn tại. |
| [trade](django/trade/test_transactions.py) | 9 | Danh mục, nguồn và phiên bản, trùng số, hóa đơn nhập lại sau khi xóa khỏi danh sách, công ty khác, duyệt hai bước, làm tròn VND, truy nguồn và Excel. |
| [ledger](django/ledger/test_purchase_ledger.py) | 12 | Nháp và ghi sổ mua, Nợ/Có, chống ghi trùng, kỳ, quyền chủ công ty, bút toán đảo, báo cáo số đã ghi, nguồn cũ và thử lại khi SQLite bận. |
| [documents](django/documents/test_documents.py) | 7 | Kiểm tra và sửa hóa đơn, phiên bản cũ, trùng khóa và quyền thao tác. |
| [history](django/reporting/test_history.py) | 5 | Lọc, phân trang, sắp xếp, tải lại workbook và tìm kiếm không dấu. |
| [ingestion](django/documents/test_ingestion.py) | 12 | XML/PDF/XLSX, giới hạn tệp, sai định dạng, ô công thức, chênh tiền/VAT nguồn, giá trị VAT trống và độ chính xác Decimal. |
| [invoice review](django/documents/test_invoice_review.py) | 7 | Định danh theo quyền, phân loại theo phiên bản, lỗi số XML, liên kết hóa đơn gốc theo công ty, truy nguồn và định dạng tiền PDF, tách bán ra khỏi sổ mua. |
| [invoice relationships](django/documents/test_invoice_relationships.py) | 6 | Áp dụng hóa đơn thay thế, điều chỉnh có dấu, phiên bản cũ, khác tháng, xung đột và phân quyền. |
| [XML profiles](django/documents/test_xml_profiles.py) | 10 | Lớp bọc XML, POS thiếu bên mua, thẻ trùng, số lượng và đơn giá, chiết khấu, phí, nhóm VAT, làm tròn và liên kết điều chỉnh có dấu, thay thế. |
| [export versions](django/reporting/test_export_versions.py) | 4 | Nhãn Excel đối soát, quyết định duyệt đúng phiên bản, số liệu lần xuất sau khi sửa nguồn và cách ly GET/POST theo công ty. |
| [join_requests](django/workspace/test_join_requests.py) | 11 | Nhận biết công ty, xác nhận gia nhập, tên đăng nhập trùng, xác thực mã mời, CSRF và điều kiện duyệt. |
| [notifications](django/administration/test_notifications.py) | 4 | Phạm vi tin, trạng thái đã đọc theo tài khoản và số yêu cầu chờ. |
| [reconciliation](django/reconciliation/test_reconciliation.py) | 13 | Ngày, tiền tệ, tổng tiền, thiếu hoặc trùng, dữ liệu Excel lỗi, cột bổ sung và lịch sử. |
| [reconciliation follow-up](django/reconciliation/test_follow_up.py) | 3 | Giao việc và cập nhật trạng thái, giữ bản chụp gốc, từ chối thành viên khác công ty, phiên bản cũ và quyền xem. |
| [reporting](django/reporting/test_reporting.py) | 5 | Tổng nguồn, nhóm, chi phí và nội dung thực tế trong workbook. |
| [invoice_period](django/reporting/test_invoice_period.py) | 10 | Tổng theo ngày, chiều và tiền tệ, hàng chờ, phiên bản duyệt, truy nguồn Excel, cách ly công ty, quyền tải, số liệu thay thế và điều chỉnh, xuất đúng kỳ và giữ bản xuất cũ. |
| [settings](django/workspace/test_settings.py) | 7 | Thiết lập, đổi mật khẩu, thông tin hồ sơ, email sai và phiên đăng nhập. |
| [system_access](django/administration/test_system_access.py) | 6 | Khởi tạo System Owner, phân quyền hệ thống, khóa tài khoản và xác thực. |
| [system_directory](django/administration/test_system_directory.py) | 2 | Tra cứu công ty và thành viên, lọc, sắp xếp và trang. |
| [workspace](django/workspace/test_workspace.py) | 4 | Quyền workspace, lời mời, phân lập truy cập và ngôn ngữ. |
| [workbook import](django/documents/test_workbook_import.py) | 11 | Chọn trang tính, ghép cột không dấu và thủ công, nhóm dòng, vị trí ô và bản gốc, lỗi số và ô, xác nhận đúng người và tệp, nhập lặp, quyền Viewer, lưu và cách ly mẫu ghép cột. |

## Playwright

**65 ca** trong **17 suite** thuộc **8 module**. Mã đi cùng tên ca trong log và là tiền tố của ảnh evidence.

| Suite | Mã và nội dung kiểm thử |
|---|---|
| [Approval](browser/suites/documents/approval.test.cjs) | `APV-01` Nhập trùng, truy nguồn, xác nhận, xuất và đối chiếu bản đã lưu. `APV-02` Thiết lập duyệt hai bước, lọc hàng chờ và duyệt bằng tài khoản khác. |
| [Authentication](browser/suites/workspace/authentication.test.cjs) | `AUTH-01` Tạo chủ công ty và đăng nhập. |
| [Settings](browser/suites/workspace/settings.test.cjs) | `SET-01` Hồ sơ, vai trò và trang bảo mật. `SET-02` Email sai. `SET-03` Mật khẩu hiện tại sai. `SET-04` Xác nhận mật khẩu khác nhau. `SET-05` Đổi mật khẩu. |
| [Invoices](browser/suites/documents/invoices.test.cjs) | `INV-01` XML/PDF/XLSX và tệp gốc. `INV-02` Chọn và tải 20 XML, ghi thời gian xử lý. `INV-03` Phân trang và lọc theo ngày. `INV-04` Xuất phần hợp lệ khi có tệp lỗi. `INV-05` Rà soát hóa đơn xung đột. `INV-06` Tìm nhà cung cấp không dấu. `INV-07` Hủy hoặc xác nhận xóa. `INV-08` Bố cục ba cổng hóa đơn và thuế trên desktop và mobile, mở đúng cổng trong tab riêng và quay lại tải XML. |
| [Invoice source](browser/suites/documents/source-review.test.cjs) | `INV-09` Nhập PDF mẫu và truy số hóa đơn về trang và dòng văn bản nguồn. |
| [Invoice relationships](browser/suites/documents/invoice-relationships.test.cjs) | `REL-01` Xem trước tác động của hóa đơn thay thế, áp dụng sau duyệt và kiểm tra tổng kỳ. |
| [Workbook import](browser/suites/documents/workbook-import.test.cjs) | `XLS-01` Chọn và nhập Excel trên mobile, xem trước nhóm dòng và tải lại tệp gốc. `XLS-02` Kiểm tra ô nguồn và dùng lại mẫu ghép đã lưu. |
| [Reporting](browser/suites/reporting/reporting.test.cjs) | `RPT-01` Chi phí hóa đơn và lô. `RPT-02` Các tab tính toán. `RPT-03` Tùy chỉnh phép tổng hợp và kết quả. `RPT-04` Tải đúng Excel đã lưu. `RPT-05` Phân trang và sắp xếp lịch sử. `RPT-06` Xóa tìm kiếm và đặt lại bộ lọc. `RPT-07` Xóa lô giữ workbook đã lưu. `RPT-08` Xóa bản xuất. |
| [Invoice summary](browser/suites/reporting/invoice-period.test.cjs) | `REG-01` Thiết lập mã số thuế, xác nhận hóa đơn mua vào, xem tổng và hàng chờ theo kỳ, tải Excel. `REG-02` Xuất sổ mua theo kỳ và kiểm tra nguồn đối chiếu từ lịch sử. |
| [Reconciliation](browser/suites/reconciliation/reconciliation.test.cjs) | `REC-01` Hai sổ không khớp. `REC-02` Mở chi tiết các giá trị đã khớp. `REC-03` Sai lệch trường và cột Excel bổ sung. `REC-04` Mở lại và lọc kết quả đã lưu. `REC-05` Giao xử lý một chênh lệch và kiểm tra nhật ký khi hoàn tất. |
| [Workspace access](browser/suites/workspace/workspace-access.test.cjs) | `WRK-01` Quyền Viewer và đổi vai trò. `WRK-02` Cách ly hồ sơ giữa công ty. `WRK-03` Sao chép mã mời và tự điền công ty. `WRK-04` Xác thực trước khi gửi yêu cầu. `WRK-05` Tin đã đọc và số yêu cầu chờ. `WRK-06` Duyệt có giới hạn thành viên. `WRK-07` Company Admin khóa thành viên và xem audit. `WRK-08` Đổi tên và thay đổi giới hạn. |
| [Multiple workspaces](browser/suites/workspace/multiple-workspaces.test.cjs) | `WRK-09` Mở hai công ty bằng cùng tài khoản và giữ công ty theo tab. |
| [Trade](browser/suites/trade/internal-documents.test.cjs) | `TRD-01` Tạo và xác nhận chứng từ bán dịch vụ nội bộ. |
| [Ledger](browser/suites/ledger/purchase-ledger.test.cjs) | `LED-01` Duyệt chứng từ mua, kiểm tra tài khoản thuế, ghi sổ và xem số phát sinh. |
| [Company provisioning](browser/suites/administration/company-provisioning.test.cjs) | `PRV-01` Chặn yêu cầu trùng công ty. `PRV-02` Chặn tên miền email không hợp lệ. `PRV-03` Mở lại biểu mẫu sau khi gửi yêu cầu, cấp, sao chép và dùng mã tạo công ty. `PRV-04` Mở lại biểu mẫu qua liên kết, tải lại trang và lịch sử trình duyệt. `PRV-05` Mở biểu mẫu trên mobile với giao diện tối khi tắt JavaScript. |
| [System administration](browser/suites/administration/system-administration.test.cjs) | `SYS-01` Cấp và thu hồi System Admin. `SYS-02` Khóa và mở khóa, báo lỗi khi thiếu lý do. `SYS-03` Sắp xếp danh bạ và audit. `SYS-04` Từ chối tài khoản thường. `SYS-05` Chặn tự archive. `SYS-06` Archive và restore thành viên. `SYS-07` Yêu cầu sao lưu trước khi xóa. |
| [Browser UI](browser/suites/interface/browser-ui.test.cjs) | `UI-01` Thao tác workspace trên mobile. `UI-02` Recent uploads và bàn phím. `UI-03` Dark mode và menu. `UI-04` Vị trí danh sách tài liệu khi mở và thu gọn Recent uploads trên desktop. `UI-05` Đổi ngôn ngữ giữ đích đăng nhập. `UI-06` Hướng dẫn tiếng Việt, gồm liên kết nhập sổ Excel và tổng hợp theo kỳ. `UI-07` Tổng tiền bản địa hóa. |

## Ngoài bộ chạy này

Đồng bộ theo lịch từ nguồn hóa đơn được cấp quyền, OCR, bố cục nhà cung cấp mới, dữ liệu doanh nghiệp thực tế, smoke test trên staging với PostgreSQL và khôi phục dữ liệu cần ca nghiệm thu riêng. Ca tải 20 XML ghi thời gian đo trên máy chạy và kiểm tra đủ kết quả. Ngưỡng đáp ứng pilot được xác nhận riêng.
