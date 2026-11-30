# Yêu cầu sản phẩm và phạm vi MVP

*Phase 1–2 · Bản dự thảo để duyệt*

## Phase 1 · Phân tích yêu cầu

### Vấn đề cần giải quyết

Kế toán nhận hóa đơn và sổ từ nhiều nguồn, nhập lại thông tin, rà soát tổng tiền, rồi gom dữ liệu vào Excel. Các bước thủ công làm tăng thời gian xử lý, khó phát hiện hóa đơn trùng và khó truy ngược từ báo cáo về chứng từ. Pilot cần chứng minh rằng hai người có thể xử lý một kỳ kế toán nhanh hơn và giải thích được từng dòng được xuất.

### Người dùng và quy trình

| Người dùng | Công việc cần hoàn thành |
|---|---|
| Người nhập liệu | Tải lô hóa đơn lên, xem kết quả từng tệp, sửa dữ liệu thiếu hoặc chưa chính xác, tìm lại chứng từ. |
| Người rà soát | Xem chứng từ nguồn và dữ liệu đã sửa, quyết định cách xử lý ngoại lệ, duyệt hóa đơn đủ điều kiện xuất. |
| Người lập sổ | Chọn kỳ, tải Excel, kiểm tra tổng và truy ngược về chứng từ. Nếu có sổ độc lập, xem chênh lệch hai chiều. |

Đề xuất pilot có một công ty và hai tài khoản do quản trị viên tạo. Một người có thể đảm nhận nhiều công việc. Quyền tự duyệt hóa đơn do mình nhập là quyết định nghiệp vụ cần xác nhận. Prototype hiện cho các thành viên cùng công ty dùng cùng luồng rà soát.

### Mô-đun và phụ thuộc

| Mô-đun | Giá trị nghiệp vụ | Phụ thuộc |
|---|---|---|
| A · Tải và quản lý chứng từ | Giữ bản gốc, theo dõi từng tệp, tải lại và tìm hồ sơ đã xử lý. | Đăng nhập, phạm vi công ty và lưu trữ riêng. |
| B · Trích xuất và chuẩn hóa | Chuẩn hóa phần đầu hóa đơn, dòng hàng, số tiền, trạng thái và nguồn. Ưu tiên XML khi có XML và PDF của cùng hóa đơn. | Mẫu chứng từ đại diện, quy tắc trường bắt buộc và giới hạn tệp. |
| C · Tự động hóa Excel | Đưa các hóa đơn đã duyệt vào sổ Excel, kiểm tra số liệu và đối chiếu với sổ khác. | Dữ liệu chuẩn hóa, trạng thái duyệt, kỳ báo cáo và mẫu Excel chuẩn. |
| D · Hóa đơn điện tử Việt Nam | Xử lý các cấu trúc XML thực tế của nguồn nhập, kiểm tra thông tin và tổng tiền. | A–C và xác nhận cách nhận diện hóa đơn thay thế, điều chỉnh hoặc bị hủy. |
| E · Kế toán xây dựng | Gom chi phí vật tư, nhà cung cấp và thầu phụ theo công trình và kỳ. | Mã công trình, quy tắc phân bổ và nguồn đối chiếu đã được người dùng xác nhận. |
| F · Kế toán logistics | Gom chi phí vận tải, nhiên liệu và nhà cung cấp theo chuyến, xe hoặc khách hàng. | Mã chuyến hoặc xe, dữ liệu vận hành và quy tắc gắn chi phí. |
| G · Báo cáo | Tạo số tổng hợp có thể truy ngược về hóa đơn và kỳ báo cáo. | Dữ liệu đã duyệt, phân loại nghiệp vụ và điều kiện tổng hợp nhất quán. |

### Ràng buộc đã xác nhận

- Chi phí trả trước bằng 0. Ưu tiên công cụ mã nguồn mở và kiểm chứng trên dữ liệu mẫu trước khi chọn dịch vụ.
- Giữ nguyên byte của tệp nguồn. Phân biệt dữ liệu nguồn, bản trích xuất, chỉnh sửa của người dùng, kết quả kiểm tra và dữ liệu xuất.
- Quy tắc tính toán phải được duyệt, có lý do và có ca kiểm thử. Các cảnh báo số học chỉ hỗ trợ rà soát.
- Thành viên một công ty chỉ truy cập dữ liệu được cấp quyền. Dữ liệu thật thuộc về môi trường đã được duyệt cho việc lưu và xử lý.
- Tệp lỗi trong một lô cần có kết quả riêng. Tác vụ dài cần trạng thái có thể theo dõi khi quy mô xử lý đòi hỏi worker.

### Rủi ro cần kiểm chứng trong pilot

| Rủi ro | Cách kiểm chứng hoặc xử lý |
|---|---|
| Hóa đơn thay thế, điều chỉnh hoặc số âm bị coi là trùng | Lấy ca thực tế, chốt cách nhận biết phiên bản và đưa trường hợp mơ hồ cho người duyệt. |
| Mẫu XML của nhiều nguồn khác nhau hoặc trường đơn vị phát sinh bị thiếu | Lấy bộ mẫu từ các nhà cung cấp thường gặp. Ghi phạm vi parser theo từng cấu trúc hoặc phiên bản đã thử. |
| Workbook khác cột, công thức hoặc quy tắc cộng dồn theo kỳ | Lấy một sổ đã kết sổ và đối chiếu cả ô trọng yếu lẫn số tổng theo kỳ. |
| Phát sinh chi phí hoặc lưu dữ liệu ở môi trường ngoài phạm vi đã duyệt | Xác nhận cách truy cập của hai người và kiểm tra cấu hình miễn phí trước khi đưa dữ liệu lên môi trường dùng chung. |

## Phase 2 · Phạm vi MVP

### Quy trình đề xuất

**Nhập XML hóa đơn mua vào → rà soát → duyệt → xuất sổ Excel theo kỳ → đối chiếu khi có sổ độc lập.**

Đầu vào đầu tiên là XML có cấu trúc xuất hiện trong bộ mẫu. Đầu ra là một workbook có cấu trúc do kế toán xác nhận. Nếu cùng hóa đơn có nhiều dòng hàng, báo cáo cần phân biệt số liệu cấp hóa đơn với số liệu cấp dòng.

| Ưu tiên | Phạm vi |
|---|---|
| **Must Have** | Hai tài khoản dùng chung một công ty. Nhập XML đơn lẻ hoặc theo lô, lưu tệp gốc, kiểm tra trùng, hiển thị lỗi từng tệp, sửa và duyệt có lịch sử, tìm theo kỳ hoặc nhà cung cấp, xuất một mẫu Excel cho kỳ đã chọn. |
| **Should Have** | Đối chiếu với một tệp XLSX độc lập cho cùng kỳ, hiển thị thiếu mỗi bên, trùng, sai ngày, sai tiền tệ hoặc sai tổng. Nâng lên Must Have nếu đối chiếu là thao tác chính hiện nay. |
| **Could Have** | Đính kèm PDF cùng hóa đơn, tổng hợp nhà cung cấp hoặc lưu một cấu hình cột xuất. Chọn dựa trên thời gian tiết kiệm trong pilot. |
| **Future Enhancements** | PDF nhiều bố cục, OCR, nhiều mẫu XLSX/CSV/XLS, VAT và quy tắc tính có phiên bản, báo cáo công trình hoặc chuyến xe, đăng ký công khai, mở rộng nhiều công ty, tích hợp hệ thống hóa đơn. |

Các giới hạn hiện có là 20 XML mỗi lô, 2 MiB mỗi tệp, 150 dòng hàng mỗi XML và 1.000 dòng mỗi sổ đối chiếu. Đây là giới hạn thử nghiệm của prototype. Số lượng thực tế và độ trễ chấp nhận được sẽ được đo trong pilot.

### Tiêu chí nghiệm thu đề xuất

1. Hai người xử lý được một kỳ mẫu từ tải lên đến tải sổ Excel. Một tệp XML lỗi có trạng thái riêng và các tệp hợp lệ vẫn được xử lý.
2. Mọi dòng đã duyệt trong báo cáo truy được về tệp nguồn và phiên bản đã duyệt. Mọi chênh lệch với sổ chuẩn có nguyên nhân hoặc quyết định xử lý ghi lại.
3. Mã số thuế, ký hiệu và số hóa đơn giữ nguyên số 0 đầu. Tiền và số lượng giữ độ chính xác theo quy ước đã duyệt. Kiểm tra tổng tiền chạy với fixture có kết quả biết trước.
4. Khi dùng đối chiếu, kịch bản nghiệm thu bao phủ khớp, thiếu mỗi bên, nhiều dòng cùng khóa, khóa lỗi và chênh lệch số liệu. Trường hợp mơ hồ được đưa ra rà soát.
5. Hai tài khoản công ty khác nhau không đọc được chứng từ hoặc kết quả riêng của nhau. Có thể phục hồi dữ liệu pilot và mở lại tệp nguồn sau khôi phục.
6. Đo thời gian thao tác trên cùng bộ hồ sơ theo quy trình cũ và quy trình mới, gồm cả thời gian sửa lỗi. Mục tiêu đề xuất là giảm ít nhất 50% thời gian thao tác, cùng với số trường phải sửa trên mỗi hóa đơn và số lỗi được phát hiện.

### Các quyết định cần người dùng xác nhận

1. Công việc ưu tiên là lập sổ mua vào theo tháng hay đối chiếu một sổ Excel có sẵn? Workbook đầu ra nào là chuẩn, gồm sheet, cột, dòng tổng và công thức cần giữ?
2. Trong kỳ mẫu, hai người phân vai ra sao? Kế toán hiện xử lý hóa đơn điều chỉnh, thay thế, VAT và sai số làm tròn như thế nào?
3. Người dùng thứ hai có cùng mạng riêng hay cần link từ xa? Trung bình và cao điểm có bao nhiêu tệp, và mẫu nào có thể ẩn thông tin để dùng kiểm thử?
