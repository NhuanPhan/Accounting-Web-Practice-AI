# Yêu cầu sản phẩm và phạm vi MVP

*Phase 1–2 · Bản dự thảo để duyệt*

## Phase 1 · Phân tích yêu cầu

### Vấn đề cần giải quyết

Kế toán nhận hóa đơn và sổ từ nhiều nguồn, nhập lại thông tin, rà soát tổng tiền, rồi gom dữ liệu vào Excel. Các bước thủ công làm tăng thời gian xử lý, khó phát hiện hóa đơn trùng và khó truy ngược từ báo cáo về chứng từ. Pilot cần chứng minh rằng một người dùng có thể tải một lô, xử lý ngoại lệ khi cần và tải Excel có thể đối chiếu với dữ liệu nguồn.

### Người dùng và quy trình

| Người dùng | Công việc cần hoàn thành |
|---|---|
| Người dùng kế toán | Đăng nhập, tải lô hóa đơn, xem kết quả và sửa ngoại lệ khi cần. Tải Excel do hệ thống tổng hợp và truy ngược về chứng từ. |
| Quản trị viên | Tạo tài khoản và gán công ty trong pilot. |

Pilot có thể dùng một công ty và hai tài khoản do quản trị viên tạo. Mỗi người thử cùng một quy trình từ đăng nhập đến tải kết quả.

### Mô-đun và phụ thuộc

| Mô-đun | Giá trị nghiệp vụ | Phụ thuộc |
|---|---|---|
| A · Tải và quản lý chứng từ | Giữ bản gốc, theo dõi từng tệp, tải lại và tìm hồ sơ đã xử lý. | Đăng nhập, phạm vi công ty và lưu trữ riêng. |
| B · Trích xuất và chuẩn hóa | Chuẩn hóa phần đầu hóa đơn, dòng hàng, số tiền, trạng thái và nguồn. Ưu tiên XML khi có XML và PDF của cùng hóa đơn. | Mẫu chứng từ đại diện, quy tắc trường bắt buộc và giới hạn tệp. |
| C · Tự động hóa Excel | Tổng hợp hóa đơn đủ điều kiện trong lô, áp dụng phép tính đã xác nhận và xuất workbook. Đối chiếu với sổ độc lập khi cần. | Dữ liệu chuẩn hóa, phạm vi lô, quy tắc tính và mẫu Excel chuẩn. |
| D · Hóa đơn điện tử Việt Nam | Xử lý các cấu trúc XML thực tế của nguồn nhập, kiểm tra thông tin và tổng tiền. | A–C và xác nhận cách nhận diện hóa đơn thay thế, điều chỉnh hoặc bị hủy. |
| E · Kế toán xây dựng | Gom chi phí vật tư, nhà cung cấp và thầu phụ theo công trình và kỳ. | Mã công trình, quy tắc phân bổ và nguồn đối chiếu đã được người dùng xác nhận. |
| F · Kế toán logistics | Gom chi phí vận tải, nhiên liệu và nhà cung cấp theo chuyến, xe hoặc khách hàng. | Mã chuyến hoặc xe, dữ liệu vận hành và quy tắc gắn chi phí. |
| G · Báo cáo | Tạo số tổng hợp có thể truy ngược về hóa đơn và lô báo cáo. | Dữ liệu đủ điều kiện, phân loại nghiệp vụ và điều kiện tổng hợp nhất quán. |

### Ràng buộc đã xác nhận

- Chi phí trả trước bằng 0. Ưu tiên công cụ mã nguồn mở và kiểm chứng trên dữ liệu mẫu trước khi chọn dịch vụ.
- Giữ nguyên byte của tệp nguồn. Phân biệt dữ liệu nguồn, bản trích xuất, chỉnh sửa của người dùng, kết quả kiểm tra và dữ liệu xuất.
- Quy tắc tính toán phải được duyệt, có lý do và có ca kiểm thử. Các cảnh báo số học chỉ hỗ trợ rà soát.
- Thành viên một công ty chỉ truy cập dữ liệu được cấp quyền. Dữ liệu thật thuộc về môi trường đã được duyệt cho việc lưu và xử lý.
- Tệp lỗi trong một lô cần có kết quả riêng. Tác vụ dài cần trạng thái có thể theo dõi khi quy mô xử lý đòi hỏi worker.

### Rủi ro cần kiểm chứng trong pilot

| Rủi ro | Cách kiểm chứng hoặc xử lý |
|---|---|
| Hóa đơn thay thế, điều chỉnh hoặc số âm bị coi là trùng | Lấy ca thực tế, chốt cách nhận biết phiên bản và đưa trường hợp mơ hồ cho người dùng rà soát. |
| Mẫu XML của nhiều nguồn khác nhau hoặc trường đơn vị phát sinh bị thiếu | Lấy bộ mẫu từ các nhà cung cấp thường gặp. Ghi phạm vi parser theo từng cấu trúc hoặc phiên bản đã thử. |
| Workbook khác cột, công thức hoặc quy tắc cộng dồn theo kỳ | Lấy một sổ đã kết sổ và đối chiếu cả ô trọng yếu lẫn số tổng theo kỳ. |
| Phát sinh chi phí hoặc lưu dữ liệu ở môi trường ngoài phạm vi đã duyệt | Xác nhận cách truy cập của hai người và kiểm tra cấu hình miễn phí trước khi đưa dữ liệu lên môi trường dùng chung. |

## Phase 2 · Phạm vi MVP

### Quy trình đề xuất

**Đăng nhập → tải hóa đơn → hệ thống tự đọc dữ liệu → kiểm tra và chuẩn hóa → tổng hợp và tính toán → xuất Excel → tải kết quả.**

Đầu vào đầu tiên là XML hóa đơn mua vào có cấu trúc xuất hiện trong bộ mẫu. Người dùng xem số tệp xử lý được và ngoại lệ của lô. Hóa đơn vượt qua kiểm tra tự động sẽ sẵn sàng để xuất. Khi có thiếu sót hoặc sai lệch cần quyết định, người dùng xem nguồn, sửa hoặc xác nhận theo quy tắc đã chốt. Hệ thống kiểm tra lại dữ liệu sau chỉnh sửa.

Đầu ra mặc định là một workbook cho chính lô vừa tải lên, gồm dữ liệu đủ điều kiện và số tổng tính theo quy tắc đã xác nhận. Báo cáo phân biệt tổng cấp hóa đơn và số tiền từng dòng hàng để tránh cộng trùng. Kỳ báo cáo có thể được thể hiện trong workbook nếu mẫu đầu ra yêu cầu.

| Ưu tiên | Phạm vi |
|---|---|
| **Must Have** | Đăng nhập, nhập XML đơn lẻ hoặc theo lô, giữ tệp gốc, tự động đọc và chuẩn hóa, kiểm tra trùng và giá trị thiếu. Hiển thị lỗi từng tệp, cho phép sửa khi cần, tự động tổng hợp và áp dụng phép tính đã xác nhận, xuất và tải một workbook cho lô. |
| **Should Have** | Tìm theo kỳ hoặc nhà cung cấp. Đối chiếu với một tệp XLSX độc lập cho cùng kỳ, hiển thị thiếu mỗi bên, trùng, sai ngày, sai tiền tệ hoặc sai tổng. |
| **Could Have** | Đính kèm PDF cùng hóa đơn, mở rộng nhóm tổng hợp hoặc lưu một cấu hình cột xuất. Chọn dựa trên thời gian tiết kiệm trong pilot. |
| **Future Enhancements** | PDF nhiều bố cục, OCR, nhiều mẫu XLSX/CSV/XLS, VAT và quy tắc tính có phiên bản, báo cáo công trình hoặc chuyến xe, đăng ký công khai, mở rộng nhiều công ty, tích hợp hệ thống hóa đơn. |

Các giới hạn hiện có là 20 XML mỗi lô, 2 MiB mỗi tệp, 150 dòng hàng mỗi XML và 1.000 dòng mỗi sổ đối chiếu. Đây là giới hạn thử nghiệm của prototype. Số lượng thực tế và độ trễ chấp nhận được sẽ được đo trong pilot.

### Tiêu chí nghiệm thu đề xuất

1. Một người dùng xử lý độc lập từ đăng nhập đến tải Excel. Với lô hợp lệ, hệ thống tự đọc, kiểm tra, chuẩn hóa, tổng hợp và tính toán. Với lô hỗn hợp, tệp lỗi có kết quả riêng và tệp hợp lệ vẫn được xử lý.
2. Từng dòng xuất thuộc phạm vi lô và truy được về tệp nguồn cùng phiên bản đã dùng. Màn hình cho thấy những tệp hoặc bản ghi được giữ lại để xử lý trước khi có thể đưa vào kết quả.
3. Mã số thuế, ký hiệu và số hóa đơn giữ nguyên số 0 đầu. Tiền và số lượng giữ độ chính xác theo quy ước đã chốt. Các tổng Excel khớp kết quả biết trước, kể cả hóa đơn nhiều dòng và lô có hóa đơn trùng.
4. Khi dùng đối chiếu, kịch bản nghiệm thu bao phủ khớp, thiếu mỗi bên, nhiều dòng cùng khóa, khóa lỗi và chênh lệch số liệu. Trường hợp mơ hồ được đưa ra rà soát.
5. Hai tài khoản công ty khác nhau không đọc được chứng từ hoặc kết quả riêng của nhau. Có thể phục hồi dữ liệu pilot và mở lại tệp nguồn sau khôi phục.
6. Đo thời gian thao tác trên cùng bộ hồ sơ theo quy trình cũ và quy trình mới, gồm cả thời gian sửa lỗi. Mục tiêu đề xuất là giảm ít nhất 50% thời gian thao tác, cùng với số trường phải sửa trên mỗi hóa đơn và số lỗi được phát hiện.

### Các quyết định cần người dùng xác nhận

1. Workbook đầu ra chuẩn có sheet, cột, dòng tổng và công thức nào? Nhóm tổng hợp cần theo lô, nhà cung cấp hay kỳ?
2. Kế toán hiện xử lý hóa đơn điều chỉnh, thay thế, trùng, VAT và sai số làm tròn như thế nào? Trường hợp nào có thể xuất lô với phần hợp lệ và trường hợp nào cần giữ cả lô để xử lý?
3. Người dùng thứ hai có cùng mạng riêng hay cần link từ xa? Trung bình và cao điểm có bao nhiêu tệp, và mẫu nào có thể ẩn thông tin để dùng kiểm thử?
