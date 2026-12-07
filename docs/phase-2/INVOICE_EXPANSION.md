# Phase 2 · Hướng dẫn hóa đơn mở rộng

Bản review cho hộ kinh doanh và cửa hàng nhỏ gồm nhận diện chiều mua/bán, truy vết số liệu XML và PDF có chữ, nhập sổ Excel theo cột và tổng hợp hóa đơn theo kỳ. Phạm vi này thực hiện một phần của 2C và 2D. [Bảng trường hóa đơn](INVOICE_FIELDS_AND_WORKFLOW.md) · [Roadmap Phase 2](../DEVELOPMENT_ROADMAP.md).

Nếu muốn làm thử từng bước từ đăng nhập đến xuất sổ và đối chiếu, mở [hướng dẫn Phase 2 có ảnh](SmartLedger-User-Guide-Phase-2.docx) cùng [bộ tệp thực hành](../../samples/phase-2/README.md).

## 1. Thiết lập cửa hàng

1. Chủ công ty vào **Cài đặt**, nhập **Mã số thuế hoặc số định danh của đơn vị** rồi chọn **Lưu mã số thuế hoặc số định danh**. Dùng mã số thuế hoặc định danh đã kiểm tra của chính cửa hàng. Hoạt động thay đổi mã được ghi trong nhật ký với phần lớn ký tự được che.
2. Khi nhập hóa đơn, nếu chỉ định danh bên mua khớp với cửa hàng, hệ thống đề xuất **Mua vào**. Nếu chỉ bên bán khớp, hệ thống đề xuất **Bán ra**. Nếu hai bên cùng khớp hoặc không xác định được bên nào, hóa đơn hiện **Chưa phân loại**.
3. Trong chi tiết hóa đơn, người có quyền xử lý có thể chọn chiều, ghi lý do và lưu trước khi xác nhận hoặc trình duyệt. Hồ sơ đã khóa cần mở phiên bản mới nếu muốn đổi chiều. Hệ thống giữ quyết định và số liệu của phiên bản cũ. [Cách tự xác nhận và duyệt hai bước](PHASE_2A.md#thử-luồng-mua-vào).

## 2. Nhập và kiểm tra XML hoặc PDF có chữ

Vào **Tổng quan** hoặc **Chứng từ → Tải hóa đơn lên**. Ưu tiên tệp XML gốc khi có cả XML và PDF. Mở tên tệp trong kết quả lô, xem **Nguồn hóa đơn**, **Các mục cần kiểm tra** và phần các trường đọc từ tệp gốc. Chọn **Tải tệp gốc** để xem lại chứng từ. Một tệp giống hệt có thể đã được nhập. Khi các tệp khác nhau có cùng MST người bán, ký hiệu và số hóa đơn, kiểm tra liên kết hồ sơ trùng và những trường chênh lệch trước khi duyệt.

| Nguồn | Cách kiểm tra |
|---|---|
| **XML** | Các mẫu nhận diện được giữ thông tin loại/kênh hóa đơn, định danh hai bên, mã CQT, tỷ giá, nhóm VAT, chiết khấu, phí và tham chiếu nếu nguồn cung cấp. Phần nguồn hiện đường dẫn thẻ và giá trị đọc được. Với hồ sơ phù hợp, SmartLedger kiểm tra số lượng × đơn giá, chiết khấu, tổng trước thuế, VAT, tổng thanh toán và làm tròn theo quy tắc của bộ đọc. Cảnh báo yêu cầu so nguồn và ghi lý do khi xử lý. Giá trị gốc được giữ trong hồ sơ. Sự hiện diện của phần chữ ký XML chỉ là thông tin từ tệp. |
| **PDF có lớp chữ** | Dùng PDF mở khóa, 1–5 trang, tối đa 2 MB. Bộ đọc hỗ trợ một số nhãn tiếng Việt và tiếng Anh có giá trị cùng dòng, gồm số và ngày hóa đơn, người bán, người mua, tiền tệ và tổng. Một số tệp chỉ lấy được phần đầu. Mở trường đã đọc để xem trang và dòng văn bản. Nếu có dấu phân cách số mơ hồ, kiểm tra PDF rồi nhập số đúng trong chi tiết. Với PDF scan hoặc bố cục chưa nhận diện, dùng XML gốc hoặc PDF có lớp chữ theo bố cục hỗ trợ. |

Khi XML ghi **Điều chỉnh** hoặc **Thay thế**, chi tiết hiển thị nội dung tham chiếu và các hồ sơ gốc tìm thấy trong cùng công ty theo MST người bán, ký hiệu, số và ngày. Mở liên kết để đối chiếu. Nếu thiếu tham chiếu hoặc chưa tìm thấy bản gốc, xem lại tệp nguồn và nhập bản gốc nếu có. Báo cáo kỳ đưa hóa đơn có quan hệ này vào **Cần rà soát** và hiện số tạm tính. Hóa đơn gốc đã xác nhận vẫn xuất hiện theo điều kiện của kỳ hiện tại. Xử lý bù trừ và thay thế sau khi chốt quy tắc kế toán cho ca đó.

## 3. Nhập một trang tính Excel có nhiều hóa đơn

1. Trong khung tải hóa đơn, mở **Nhập sổ hóa đơn Excel**. Bấm **Chọn tệp Excel**, kiểm tra tên tệp rồi bấm **Chọn trang tính**. Dùng `.xlsx` tối đa 2 MB. Mỗi lượt chọn một trang tính, tối đa 500 dòng dữ liệu, 100 hóa đơn và 150 dòng hàng cho mỗi hóa đơn. Dòng tiêu đề nằm trong 20 dòng đầu, các cột đọc nằm trong 40 cột đầu.
2. Chọn trang tính và dòng tiêu đề, rồi đọc tiêu đề cột. Kiểm tra và chọn đúng cột cho **Số hóa đơn**, **Ký hiệu**, **Ngày hóa đơn**, **MST người bán**, **Tên người bán**, **Tiền tệ** và **Tổng thanh toán**. Ghép thêm các trường có dữ liệu cần dùng như MST người mua, VAT hoặc dòng hàng. Chọn dấu chấm hay dấu phẩy thập phân cho ô số lưu dưới dạng văn bản.
3. Lưu MST, ký hiệu và số hóa đơn dưới dạng văn bản để giữ số `0` đầu. Dùng ô ngày Excel hoặc `YYYY-MM-DD`. Dùng giá trị số đã tính trong các cột nhập, chẳng hạn **Dán đặc biệt → Giá trị** nếu workbook có công thức. Với số tiền dạng văn bản, bỏ dấu tách hàng nghìn.
4. Với hóa đơn có nhiều dòng hàng, lặp lại MST người bán, ký hiệu và số hóa đơn ở từng dòng. Nếu lặp ngày, tiền tệ hoặc tổng thanh toán, các giá trị của cùng hóa đơn phải nhất quán. Chọn **Xem trước hóa đơn** để kiểm tra số hóa đơn được nhóm, tổng thanh toán, số dòng nguồn và các cảnh báo. Nếu có lỗi ô, sửa workbook rồi xem trước lại.
5. Chọn **Lưu hóa đơn đã nhập**. Nếu trình duyệt yêu cầu chọn lại tệp, dùng đúng workbook vừa xem trước. Lô mới chứa một hồ sơ nháp cho mỗi hóa đơn. Tệp Excel gốc được giữ và chia sẻ giữa các hồ sơ của lượt nhập. Trong chi tiết, xem vị trí như `'So thang 11'!I3` để truy về ô. Sau khi xác nhận, tổng tiền hóa đơn tính một lần cho cả nhóm dòng.

Mục **Đối chiếu** tiếp tục dành cho việc so hóa đơn SmartLedger với sổ Excel bên ngoài. Cột được ghép trong màn hình nhập theo lượt. Mẫu ghép cột lưu theo công ty, nhập nhiều hóa đơn từ nhiều trang tính trong một lượt và hỗ trợ CSV/XLS còn ở lộ trình.

## 4. Tổng hợp theo kỳ và tải Excel

1. Mở **Tổng hợp hóa đơn** ở thanh bên. Mặc định là tháng hiện tại. Chọn lại từ ngày, đến ngày hoặc lọc theo chiều mua/bán, tiền tệ và nhà cung cấp.
2. **Tổng theo kỳ** dùng phiên bản đã tự xác nhận hoặc đã duyệt có chiều xác định, tách tiền tệ. Mở số lượng để xem các hồ sơ của nhóm. Dấu gạch ngang ở cột trước thuế hoặc tiền thuế cho biết dữ liệu của nhóm chưa đầy đủ. Số `0` thể hiện giá trị đã ghi nhận.
3. Chọn **Cần rà soát** để xem hồ sơ nháp, chờ duyệt, thiếu ngày, chưa phân loại, đã loại hoặc có quan hệ điều chỉnh/thay thế cùng lý do. Hồ sơ thiếu ngày hiện riêng trong hàng chờ vì chưa xác định được kỳ. Bấm tên hoặc số hóa đơn để xem nguồn.
4. Người có quyền xử lý chọn **Tải Excel**. Workbook có ba sheet tiếng Việt gồm **Tổng hợp kỳ**, **Danh sách hóa đơn** và **Cần rà soát**. Tệp ghi kỳ, bộ lọc, thời điểm xuất, mã hồ sơ, tên tệp gốc, phiên bản và mã quyết định duyệt khi có. Báo cáo được tạo tại thời điểm tải. Với nhu cầu tải lại một bản đã lưu để đối chiếu, dùng **Xuất sổ hóa đơn đã duyệt** và mục **Lịch sử** theo luồng 2A.

Sổ hóa đơn đã duyệt xuất mới và nguồn đối chiếu mặc định bỏ qua hồ sơ đã phân loại bán ra và hồ sơ XML có quan hệ cần rà soát. Tập hồ sơ của từng bản xuất đã lưu được giữ theo lần xuất đó. Dùng **Tổng hợp hóa đơn** để xem riêng số mua, số bán và hàng chờ.

Báo cáo dùng để kiểm tra và bàn giao số tiền trên hóa đơn. Người phụ trách rà soát số liệu trước khi dùng cho ghi sổ, kê khai hoặc báo cáo tài chính.

## 5. Thử với dữ liệu mẫu

1. Tạo công ty thử, chọn chế độ tự xác nhận và đặt mã cửa hàng là `0000000002`. Tải [XML mẫu](../../samples/example-invoice.xml). Hóa đơn `0000123` lập ngày 25/11/2026 sẽ có chiều mua vào và tổng **110.000 VND**. Mở chi tiết, xác nhận và kiểm tra tổng tháng 11/2026.
2. Tạo workbook thử với trang tính `So thang 11` và các tiêu đề dưới đây ở dòng 2. Đặt ba cột MST bên bán, số hóa đơn và MST bên mua ở kiểu **Văn bản** trước khi điền. Dùng ô ngày Excel hoặc nhập ngày thành chuỗi `2026-11-25`. Ghép các cột trong màn hình nhập.

| MST bên bán | Ký hiệu | Số hóa đơn | Ngày hóa đơn | Tên bên bán | MST bên mua | Tiền tệ | Tổng thanh toán | Tên hàng | Thành tiền |
|---|---|---|---|---|---|---|---:|---|---:|
| 0000000001 | C26DEMO | 0000411 | 2026-11-25 | Nhà cung cấp mẫu | 0000000002 | VND | 110000 | Hộp giấy | 60000 |
| 0000000001 | C26DEMO | 0000411 | 2026-11-25 | Nhà cung cấp mẫu | 0000000002 | VND | 110000 | Nhãn dán | 40000 |
| 0000000002 | C26DEMO | 0000412 | 2026-11-25 | Cửa hàng mẫu | 0000000003 | VND | 220000 | Đơn bán mẫu | 220000 |

3. Xem trước phải có hai hóa đơn. Số `0000411` gồm dòng 3 và 4 với tổng **110.000 VND**. Số `0000412` là bán ra. Thử đổi ô `H4` thành `170000` ở bản sao workbook để thấy lỗi khác tổng giữa hai dòng cùng khóa. Dùng lại workbook đúng để lưu sau khi xem trước.
4. Xác nhận hóa đơn `0000411`, giữ `0000412` ở nháp. Tổng mua tháng 11/2026 là **220.000 VND** từ hai hóa đơn nếu đã xác nhận XML mẫu ở bước 1. Hóa đơn bán **220.000 VND** hiện trong hàng chờ. Xác nhận nó để thấy nhóm bán ra riêng với tổng **220.000 VND**. Tải Excel và truy lại một hồ sơ từ mã hoặc tên tệp.
5. Thử [PDF có chữ mẫu](../../register/static/register/smartledger-invoice-example.pdf) trong lô riêng. Mở các trường nguồn để kiểm tra trang và dòng. Thử một PDF chỉ có ảnh để xác nhận hệ thống hướng dẫn tải nguồn có chữ hoặc XML.

## 6. Bàn giao kỹ thuật

- Từ bản 2A đã có `0015_invoice_approval`, áp dụng `0016_invoice_classification` trên cơ sở dữ liệu thử hoặc bản sao có quyền sử dụng. Migration thêm mã định danh công ty và chiều hóa đơn. Hồ sơ cũ giữ chiều chưa phân loại cho đến khi được rà soát và lưu theo quy trình. `run-local.ps1` áp dụng migration trước khi mở bản dev. [Thiết lập local](../DEPLOYMENT_GUIDE.md).
- Kiểm tra XML và quan hệ, truy nguồn PDF, nhóm và xác minh ô Excel, tổng theo kỳ, quyền tải và dữ liệu khác công ty. Các ca trình duyệt đại diện gồm `INV-09`, `XLS-01` và `REG-01`. [Ma trận kiểm thử](../../automation/COVERAGE.md) · [Cách chạy Deployment Evidence](../TEST_AUTOMATION.md).
- Review với dữ liệu giả lập trước khi ghép vào `staging`. 2B nhiều công ty, quyết định kế toán điều chỉnh/thay thế, lưu mẫu Excel theo công ty, OCR, đồng bộ có cấp quyền và pilot 2E còn là các mục lộ trình riêng.
