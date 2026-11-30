# Kiến trúc hệ thống

*Phase 3 · Bản dự thảo để duyệt*

## Kiến trúc đề xuất

```mermaid
flowchart LR
    U["Hai người dùng"] --> W["Trình duyệt"]
    W --> A["Django · đăng nhập, tải tệp, rà soát"]
    A --> X["Đọc XML · chuẩn hóa · kiểm tra"]
    A --> S[("Lưu trữ riêng · bản gốc")]
    X --> D[("Cơ sở dữ liệu · chứng từ và lịch sử")]
    A --> D
    D --> E["Xuất hoặc đối chiếu XLSX"]
    E --> W
```

1. Django xác thực người dùng bằng session và xác định công ty từ tài khoản. Giao diện hiển thị danh sách chứng từ, trạng thái, màn hình rà soát và biểu mẫu tải Excel.
2. Khi nhận XML, hệ thống kiểm tra kích thước, tính SHA-256 theo công ty và lưu bản gốc riêng. Bộ đọc nhận diện cấu trúc của tệp và trả về phần đầu hóa đơn cùng các dòng hàng. Lỗi và cảnh báo gắn với từng tệp.
3. Người dùng xem giá trị nguồn, sửa hoặc bổ sung, rồi duyệt. Cơ sở dữ liệu lưu phiên bản, người thực hiện và lý do. Xuất Excel lấy dữ liệu đã duyệt trong kỳ đã chọn khi chức năng theo kỳ được nghiệm thu.
4. Đối chiếu đọc một XLSX theo cột đã thỏa thuận và so với hóa đơn đã duyệt. Kết quả trả về trình duyệt. Cơ sở dữ liệu nhận các thay đổi qua luồng duyệt riêng.

## Đánh giá công nghệ

| Quyết định | Đánh giá |
|---|---|
| **Python, Django và giao diện HTML của Django** | Giữ đường đi hiện tại cho pilot. Django hỗ trợ session, CSRF, biểu mẫu, phân trang và quản trị tài khoản. FastAPI và React phù hợp khi cần API công khai hoặc frontend triển khai độc lập. Lựa chọn đó có thêm công việc về đăng nhập, kiểm thử và triển khai. Streamlit phù hợp để khám phá dữ liệu nội bộ. Luồng duyệt chứng từ thực tế cần kiểm soát hồ sơ và quyền theo công ty. |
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

Tích hợp trực tiếp nhà cung cấp hóa đơn hoặc hệ thống cơ quan thuế là quyết định riêng sau pilot. Đánh giá tài liệu và API chính thức, quyền truy cập, xác thực, điều khoản và phí, quy định áp dụng và yêu cầu bảo vệ dữ liệu trước khi đề xuất tích hợp.
