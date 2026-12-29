# Kiến trúc hệ thống

## Cấu trúc mã nguồn

SmartLedger dùng một repo với hai phần độc lập về cách chạy. Ứng dụng Django nằm ở `accounting/` và `register/`. Bộ kiểm thử có cấu hình, dependencies trình duyệt và công cụ thu bằng chứng riêng ở `automation/`. Một PR có thể cập nhật nghiệp vụ, testcase và tài liệu cùng lúc, và CI chạy chúng trên cùng commit. Xem xét repo riêng khi ứng dụng và automation có vòng đời phát hành hoặc quyền truy cập riêng.

| Gói | Phạm vi |
|---|---|
| `accounting/` | Cấu hình Django, điểm khởi chạy và ghép route của các mô-đun. |
| `register/workspace/` | Đăng nhập, tài khoản, lời mời, phân quyền công ty và thiết lập. |
| `register/administration/` | Phân quyền cấp hệ thống, trạng thái tài khoản và công ty, nhật ký quản trị, xác nhận và xử lý xóa công ty. |
| `register/documents/` | Đọc XML/PDF/Excel, lưu bản gốc, kiểm tra và rà soát hóa đơn. |
| `register/batches/` | Nhập theo lô, trạng thái từng tệp, xử lý trùng và quy trình tải Excel theo lô. |
| `register/reporting/` | Tính toán, phân bổ chi phí, nội dung workbook và lịch sử xuất. |
| `register/reconciliation/` | Đọc sổ đối chiếu, so sánh với hóa đơn trong công ty, hiển thị chi tiết từng dòng và lưu lịch sử đối chiếu. |
| `register/trade/` | Danh mục theo công ty, chứng từ mua và bán dịch vụ, duyệt và xuất sổ nội bộ. |
| `register/ledger/` | Tài khoản và kỳ kế toán, bút toán mua dịch vụ, ghi sổ, đảo và báo cáo phát sinh. |
| `register/excel/` | Đọc workbook có giới hạn, ánh xạ tiêu đề tiếng Việt và tiếng Anh, định dạng sheet dùng chung. |
| `register/models/` | Model nhóm theo nghiệp vụ. `register.models` là điểm import dùng chung. |
| `register/templates/register/` và `register/static/register/` | Template và JavaScript theo nghiệp vụ, cùng các thành phần dùng chung. |
| `automation/` | Cấu hình kiểm thử cách ly, test Django, suite trình duyệt, dữ liệu giả lập và trình thu log và ảnh. |

Luồng xử lý đi từ `accounting/urls.py` đến URL và view của mô-đun, rồi đến form, dịch vụ nghiệp vụ và model. View kết xuất template của mô-đun hoặc trả tệp tải xuống. Template kế thừa `register/base.html`, dùng lại thành phần trong `components/` và tải JavaScript khi màn hình cần.

Tên route, nhãn Django `register`, điểm import `register.models` và các migration cũ giữ ổn định để liên kết và cơ sở dữ liệu hiện có tiếp tục hoạt động. Chạy `makemigrations --check --dry-run` khi di chuyển model. Sắp xếp và tìm kiếm dùng chung nằm trong `register/table_sort.py` và `register/search.py`. Xem [quy tắc phát triển](../CODEX_RULES.md) và [hướng dẫn automation](../automation/README.md).

## Kiến trúc đề xuất

Sơ đồ và các bước dưới đây mô tả luồng Phase 1.

```mermaid
flowchart LR
    U["Người dùng"] --> W["Trình duyệt"]
    W --> A["Django · đăng nhập và tải lô"]
    A --> X["Đọc XML · chuẩn hóa · kiểm tra"]
    A --> S[("Lưu trữ riêng · bản gốc")]
    X --> D[("Cơ sở dữ liệu · chứng từ và lịch sử")]
    A --> D
    X -->|Cần xử lý| R["Người dùng rà soát ngoại lệ"]
    R --> X
    D --> T["Tổng hợp và tính theo lô"]
    T --> E["Tạo Excel"]
    E --> W
```

1. Django xác thực người dùng bằng session. URL `/workspaces/<id>/…` xác định công ty của từng tab và máy chủ kiểm tra tư cách thành viên. URL cũ chọn công ty duy nhất của tài khoản. Mỗi lần tải tạo một lô để theo dõi chứng từ, kết quả xử lý và lần xuất Excel.
2. Khi nhận XML, hệ thống kiểm tra kích thước, tính SHA-256 theo công ty và giữ bản gốc riêng. Bộ đọc nhận diện cấu trúc, chuẩn hóa phần đầu và dòng hàng, rồi kiểm tra điều kiện xuất. Lỗi và cảnh báo gắn với từng tệp.
3. Dữ liệu đạt kiểm tra đi thẳng vào khâu tổng hợp. Với ngoại lệ, người dùng xem nguồn, sửa hoặc xác nhận theo quy tắc đã thống nhất. Hệ thống ghi phiên bản và chạy lại kiểm tra.
4. Hệ thống xác định các bản ghi đủ điều kiện trong lô, tính theo bộ quy tắc đã chốt và tạo workbook tải xuống. Mỗi lần xuất lưu dữ liệu đầu vào và phiên bản quy tắc để truy lại. Đối chiếu với XLSX độc lập là một thao tác riêng khi cần.

### Duyệt và xuất Excel ở Phase 2A

- `register/documents/invoice.py` kiểm dữ liệu nguồn. `register/documents/approval.py` quyết định theo công ty, người dùng, phiên bản và chế độ duyệt. `Document.status` theo dõi xử lý tệp, `Document.approval_state` theo dõi quyết định nội bộ. `Review` giữ hành động, phiên bản, người thực hiện, chế độ và số liệu tại thời điểm quyết định.
- `register/reporting/exports.py` chọn các phiên bản đủ điều kiện cho bản đã xác nhận và lưu tập phiên bản cùng bản chụp dữ liệu đối chiếu. Bản xuất từ lô có nhãn đối soát. `register/reconciliation/views.py` dùng bản chụp của lần xuất đã chọn và tra lịch sử quyết định theo phạm vi công ty.

### Đọc nhiều mẫu và tổng hợp theo kỳ

- `register/documents/invoice.py` đọc XML và giữ giá trị nguồn theo đường dẫn thẻ. `pdf.py` trích trường theo nhãn và ghi trang cùng dòng văn bản. `workbook_register.py` nhóm các dòng Excel theo mã số thuế bên bán, ký hiệu và số hóa đơn, giữ vị trí ô. `workbook_views.py` kiểm lại tệp và cấu hình cột đã xác nhận trước khi `workbook_import.py` lưu lô. Nhiều hồ sơ Excel có thể cùng trỏ đến tệp gốc riêng của công ty.
- `register/documents/classification.py` gợi ý chiều hóa đơn khi định danh workspace chỉ khớp một bên. Người rà soát có thể đổi chiều trong bản nháp. `register/reporting/period.py` tính tổng từ bản chụp quyết định đúng phiên bản và đưa các hồ sơ còn vướng vào hàng chờ. [Hướng dẫn mở rộng hóa đơn](phase-2/INVOICE_EXPANSION.md)

## Đánh giá công nghệ

| Quyết định | Đánh giá |
|---|---|
| **Python, Django và giao diện HTML của Django** | Giữ nền tảng hiện tại cho pilot. Django hỗ trợ session, CSRF, biểu mẫu, phân trang và quản trị tài khoản. FastAPI và React phù hợp khi cần API công khai hoặc frontend triển khai độc lập. Lựa chọn đó có thêm công việc về đăng nhập, kiểm thử và triển khai. Streamlit phù hợp để khám phá dữ liệu nội bộ. Luồng chứng từ cần kiểm soát hồ sơ và quyền theo công ty. |
| **`defusedxml` và `openpyxl`** | Đọc cấu trúc XML tập trung và tạo workbook nhiều sheet. So sánh tiền bằng `Decimal`. Thử nghiệm độ tương thích của workbook đích nếu có công thức, đối tượng nhúng hoặc định dạng đặc biệt. |
| **SQLite local, PostgreSQL khi dùng chung** | SQLite giúp khởi động nhanh trên một máy. Khi cần lưu từ xa hoặc số lượt ghi đồng thời tăng, xác minh phiên bản PostgreSQL với cùng bộ kiểm thử và diễn tập chuyển dữ liệu trước khi dùng. |
| **Tệp riêng trên máy hoặc object storage riêng** | Giữ nguyên tệp nguồn và kiểm soát tải xuống qua Django. Nếu dùng object storage, dùng bucket private, khóa theo công ty và phân quyền qua backend. Chuyển metadata và tệp theo một manifest để đối chiếu sau khôi phục. |
| **Bộ đọc PDF theo từng bố cục và OCR local ở giai đoạn sau** | Đo khả năng đọc văn bản và bảng trước, sau đó đánh giá OCR tiếng Việt với bản scan đại diện. Gắn kết quả đọc với trang nguồn để người dùng kiểm chứng. |

## Xử lý tải và theo dõi vận hành

Prototype xử lý đồng bộ các XML và XLSX nằm trong giới hạn nhỏ. Pilot cần đo thời gian nhập một lô đại diện và phản hồi khi hai người thao tác. Khi thêm PDF, OCR hoặc tác vụ vượt ngân sách thời gian phản hồi đã chốt, web ghi một job và trả mã theo dõi. Worker đọc tệp riêng, cập nhật trạng thái **Pending → Processing → Completed hoặc Failed**. Mỗi lần chạy mang mã tệp và phiên bản bộ đọc, giúp chạy lại mà tránh tạo thêm hóa đơn. Bổ sung thời hạn chạy và thu hồi tệp tạm khi có worker.

Theo dõi mã tác vụ, thời lượng, số tệp thành công và lỗi từng loại. Thông tin hóa đơn, tệp gốc, token và secret nằm ngoài log. Dùng phân trang cho danh sách và đo truy vấn trước khi thêm cache, pool riêng hoặc partition.

## Triển khai và chi phí

| Phương án | Chi phí và giới hạn đã xác minh | Công việc cần hoàn tất |
|---|---|---|
| **Local trên máy sẵn có** | Công cụ mã nguồn mở, chi phí hạ tầng mới bằng 0. Dung lượng, thời gian máy hoạt động và bản sao lưu phụ thuộc vào người vận hành. | Chạy prototype qua loopback. Nếu hai người truy cập qua mạng riêng, chuẩn bị máy chủ WSGI, HTTPS, tài khoản tách biệt, dữ liệu ngoài thư mục đồng bộ và kiểm thử phục hồi. |
| **Render Free cho web** | Dịch vụ miễn phí ngủ sau 15 phút không hoạt động. Filesystem cục bộ có thể mất khi restart hoặc deploy. Nếu tài khoản không có phương thức thanh toán, vượt hạn mức có thể tạm dừng dịch vụ hoặc build. Khi đã thêm phương thức thanh toán, vượt hạn mức có thể phát sinh phí. [Render Free](https://render.com/docs/free) · [Render FAQ](https://render.com/docs/faq) | Dùng bản demo với dữ liệu giả lập hoặc đã ẩn thông tin. Xác minh điều kiện đăng ký tại thời điểm triển khai và dừng ở cấu hình không phát sinh phí. Dùng PostgreSQL và lưu trữ tệp bền vững bên ngoài web service. |
| **Supabase Free cho PostgreSQL và Storage** | Hạn mức 500 MB cơ sở dữ liệu, 1 GB tệp và dự án có thể tạm dừng sau một tuần không hoạt động. Vượt hạn mức liên tục có thể bị giới hạn. Pilot cần backup tự quản cho cả DB và tệp. [Supabase Pricing](https://supabase.com/pricing) · [Billing FAQ](https://supabase.com/docs/guides/platform/billing-faq) · [Database Backups](https://supabase.com/docs/guides/platform/backups) | Xác minh yêu cầu thẻ và quota khi đăng ký. Kiểm thử cấu hình kết nối, bucket private, bảo vệ phần tải xuống, sao lưu và khôi phục sau khi cấu hình được duyệt. |

Mặc định vận hành là local. Nhánh cloud chỉ được chọn nếu người thử thứ hai cần truy cập từ xa và nhóm có dữ liệu phù hợp để demo. Ước tính chi phí vận hành cho môi trường trả phí sẽ dựa trên lượng XML/PDF, dung lượng giữ bản gốc và yêu cầu sao lưu sau pilot.

Phase 2A dự kiến kết nối chỉ đọc một nguồn hóa đơn mua vào được cấp quyền cho một công ty pilot. Xác minh phương thức tích hợp, quyền, môi trường thử, điều khoản và phí trước khi bật đồng bộ. Dùng XML mẫu để thử luồng nội bộ trong lúc chờ quyền. Xem [mốc triển khai Phase 2](DEVELOPMENT_ROADMAP.md#mốc-thực-hiện) để tra điều kiện nghiệm thu đồng bộ và pilot.
