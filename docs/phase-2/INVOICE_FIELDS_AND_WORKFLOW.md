# Trường hóa đơn và luồng tổng hợp cho hộ kinh doanh

Bản khảo sát ngày 06/12/2026. Mục tiêu là gom hóa đơn mua vào và bán ra của một cửa hàng nhỏ vào cùng chỗ, xem tổng theo kỳ, sửa các ngoại lệ và bàn giao Excel có thể truy về nguồn. Bộ trường bên dưới dùng để thiết kế SmartLedger và kiểm thử từng kiểu đầu vào.

## 1. Những mẫu cần khảo sát

XML, PDF và Excel là định dạng tệp. Cùng một hóa đơn GTGT có thể đến dưới dạng XML gốc, PDF tải từ nhà cung cấp và một dòng trong sổ Excel. Các tệp có thể cùng tham chiếu một hóa đơn trong SmartLedger. Hệ thống lưu riêng loại hóa đơn, kênh lập như máy tính tiền, quan hệ như điều chỉnh/thay thế và hướng mua/bán của cửa hàng. Ví dụ một hóa đơn bán hàng do nhà cung cấp lập vẫn là hóa đơn mua vào của cửa hàng.

| Mẫu | Thông tin thường thấy | Cách xử lý ban đầu |
|---|---|---|
| Hóa đơn GTGT | Số, ký hiệu và ngày lập, thông tin hai bên, bảng hàng, tiền trước thuế, VAT và tổng thanh toán. Có thể có nhiều thuế suất, chiết khấu hoặc ngoại tệ. | Ưu tiên XML gốc. Kiểm phần tiền theo từng nhóm thuế, giữ nguyên số trên nguồn. |
| Hóa đơn bán hàng | Thông tin người bán, định danh hóa đơn, hàng hóa hoặc dịch vụ và số thanh toán. Có mẫu thiếu phần VAT chi tiết. | Nhận diện loại trước khi áp dụng kiểm tra thuế. Giữ trường thiếu ở trạng thái chưa có dữ liệu. |
| Hóa đơn điện tử khởi tạo từ máy tính tiền | Bên bán, mặt hàng, số lượng, đơn giá, giá thanh toán, thời điểm lập và mã hoặc dữ liệu tra cứu. Thông tin người mua có thể chỉ xuất hiện khi người mua yêu cầu. Chi tiết VAT phụ thuộc trường hợp. | Cho phép thiếu dữ liệu người mua trong hồ sơ phù hợp. Xác định hướng bán ra nếu bên bán khớp với mã của cửa hàng. |
| Hóa đơn điều chỉnh hoặc thay thế | Định danh riêng, tham chiếu hóa đơn trước đó và các nội dung hoặc số liệu thay đổi. | Giữ cả hai bản, nối quan hệ và đưa ca chưa rõ vào rà soát trước khi tính tổng. |
| Biên nhận, phiếu tính tiền, file báo giá hoặc bảng kê bán hàng | Có thể có ngày, mặt hàng và số tiền, với mức độ đầy đủ khác nhau. | Phân loại theo nội dung và mẫu dữ liệu. Cho phép lưu chứng từ tham khảo, chỉ đưa vào danh sách hóa đơn sau khi nhận diện được nghiệp vụ. |

Nội dung HĐĐT phụ thuộc loại và trường hợp. Chữ ký người mua, mã cơ quan thuế, nhóm ngành nghề và trường bổ sung cần hiểu theo hồ sơ cụ thể. Bản PDF có thể sắp xếp hoặc hiển thị các trường khác nhau. Nhận diện một tên nhãn hoặc hình chữ ký trên PDF chưa đủ để xác minh chữ ký số. [Hướng dẫn nội dung HĐĐT của Chính phủ](https://xaydungchinhsach.chinhphu.vn/huong-dan-noi-dung-phai-co-khi-lap-hoa-don-dien-tu-119260716103037061.htm) · [Hướng dẫn XML và PDF của VNPT](https://vinaphonehanoi.vnpt.vn/tin-tuc-chi-tiet/huong-dan-chi-tiet-doc-tai-va-luu-tru-xml-hoa-don-dien-tu-893)

## 2. Bảng trường dùng chung

**Cốt lõi** là dữ liệu cần cho tổng hợp thông thường. **Theo mẫu** áp dụng khi loại hóa đơn có trường đó hoặc khi người dùng cần báo cáo chi tiết hơn. Chứng từ thiếu dữ liệu cần thiết vẫn có thể lưu và rà soát. Các ví dụ thẻ XML thể hiện nhóm đang gặp, từng bộ đọc kiểm đúng phiên bản và vị trí thẻ.

| Nhóm | Trường chuẩn hóa | Ví dụ từ XML | Nhãn PDF hoặc cột Excel thường gặp | Ưu tiên |
|---|---|---|---|---|
| Định danh hóa đơn | Loại hóa đơn, tên hóa đơn, ký hiệu mẫu số, ký hiệu, số, ngày lập, giờ lập khi có | `TTChung/THDon`, `KHMSHDon`, `KHHDon`, `SHDon`, `NLap` | Mẫu số, Ký hiệu, Số HĐ, Invoice No, Ngày hóa đơn | Cốt lõi, giữ giờ nếu nguồn cung cấp |
| Người bán | Tên, mã số thuế/định danh, địa chỉ | `NBan/Ten`, `MST`, `DChi` | Đơn vị bán, Nhà cung cấp, MST bên bán, Seller tax code | Tên và định danh để khớp, địa chỉ theo mẫu |
| Người mua | Tên, mã số thuế/định danh theo nguồn, địa chỉ | `NMua/Ten`, `MST`, `DChi` | Tên người mua, Đơn vị mua, MST bên mua, Buyer name | Theo mẫu, hỗ trợ bán lẻ thiếu thông tin người mua |
| Tiền tệ | Mã tiền, tỷ giá theo hóa đơn khi có | `DVTTe`, `TGia` | Tiền tệ, Currency, Tỷ giá | Mã tiền để cộng đúng, giữ nguồn và giá trị tỷ giá khi có |
| Chi tiết mặt hàng | STT, mã hàng, tên/mô tả, đơn vị, số lượng, đơn giá, tính chất dòng | `DSHHDVu/HHDVu`, `TChat`, `STT`, `MHHDVu`, `THHDVu`, `DVTinh`, `SLuong`, `DGia` | Tên hàng, SKU, ĐVT, SL, Đơn giá, Ghi chú/Khuyến mại | Theo dòng, bảng kê tổng có thể thiếu cả nhóm |
| Tiền và thuế theo dòng | Giá trị hàng, chiết khấu, tiền trước thuế, loại/thuế suất, tiền thuế và giá sau thuế nếu có | `TLCKhau`, `STCKhau`, `ThTien`, `TSuat` | Thành tiền, % CK, Tiền CK, Thuế suất, Tiền VAT, Thành tiền sau thuế | Theo mẫu, giữ rõ số nào trước hoặc sau thuế |
| Bảng tổng tiền thuế | Thuế suất hoặc mã nhóm, cơ sở tính thuế, số thuế của từng nhóm | `THTTLTSuat/LTSuat`, `TSuat`, `ThTien`, `TThue` | Cộng theo thuế suất, Thuế GTGT theo nhóm | Khi nguồn có phân nhóm hoặc hóa đơn nhiều thuế suất |
| Tổng tiền hóa đơn | Tổng trước thuế, tổng thuế, chiết khấu tổng, phí/phụ thu, tổng thanh toán, tiền bằng chữ khi có | `TToan/TgTCThue`, `TgTThue`, `TTCKTMai`, `TgTTTBSo`, `TgTTTBChu` | Cộng tiền hàng, Tổng VAT, Tổng cộng thanh toán, Grand total | Tổng thanh toán là cốt lõi để cộng vào kỳ, các khoản cấu thành theo mẫu |
| Liên kết và truy cứu | Gốc/điều chỉnh/thay thế, tham chiếu bản gốc, mã CQT, mã tra cứu, thời điểm ký, thông tin chữ ký có trong nguồn | `MCCQT`, `DSCKS` và trường tham chiếu theo phiên bản XML | Điều chỉnh cho số…, Mã CQT, Mã tra cứu, QR, Ngày ký | Theo mẫu. Ngày ký và ngày tải tách khỏi ngày lập dùng để tổng hợp |
| Trường mở rộng | Nhóm ngành, hợp đồng, đơn hàng, mã khách hàng, ghi chú, phương thức thanh toán ghi trên hóa đơn | Thẻ theo mẫu hoặc trường bổ sung | Hợp đồng, PO, Chi nhánh, Tiền mặt/Chuyển khoản | Giữ lại khi có. Trường Excel như `Ngày xuất Excel` xuất hiện trong chi tiết, tách khỏi ngày hóa đơn |

Ngoài dữ liệu trên hóa đơn, SmartLedger cần lưu **cửa hàng**, **hướng mua/bán/chưa rõ**, **nhóm chi phí do người dùng chọn**, **tệp gốc**, **trang PDF hoặc sheet và ô Excel hoặc vị trí XML**, **phiên bản bộ đọc**, **giá trị nguồn** và **giá trị đã xác nhận**. Người dùng bấm vào số tổng để về hóa đơn, rồi về đúng vị trí dữ liệu. Trạng thái đã thu/đã trả nếu thêm sau phải đến từ ghi nhận thanh toán riêng.

### Quy tắc bảo toàn dữ liệu

- Lưu MST, ký hiệu và số hóa đơn dạng văn bản, kể cả số `0` ở đầu. Với Excel đã lưu sai kiểu và mất số `0`, yêu cầu đối chiếu nguồn trước khi ghép.
- Lưu giá trị tiền kiểu `Decimal`, cùng tiền tệ và cách đọc dấu phân cách đã xác nhận. Ô trống, số `0`, thuế suất `0%` và mã thuế đặc biệt là các giá trị khác nhau. Khi thiếu tỷ giá được xác nhận, hiển thị riêng VND và ngoại tệ.
- Phân biệt **nguồn thiếu trường**, **trường không áp dụng** và **tệp có trường nhưng bộ đọc chưa đọc được**. Dòng diễn giải hoặc bản điều chỉnh chỉ sửa thông tin có thể thiếu số tiền. Giữ hồ sơ và quan hệ, chỉ cộng khi có số và quy tắc phù hợp.
- Lưu dữ liệu nguồn và số tính kiểm tra riêng. Khi số gốc lệch với phép kiểm, hiện các giá trị cạnh nhau và ghi lý do khi người dùng xác nhận sửa. Kiểm tiền trước thuế, thuế, phí và chiết khấu theo công thức áp dụng cho mẫu đã biết.
- Bản sao trùng byte có thể bỏ khâu nhập lại. Khi khác định dạng, dùng định danh đủ chắc trong đúng cửa hàng, đối chiếu ngày, tiền tệ và số. Nếu khớp, gộp ở cấp hóa đơn và giữ liên kết tới các tệp. Nếu thiếu khóa hoặc cùng khóa khác số, hiển thị xung đột để người dùng kiểm tra.
- Giữ quyết định duyệt theo phiên bản. Liên kết điều chỉnh và thay thế theo tài liệu nguồn và quy tắc đã được review. Trường hợp thiếu bản gốc hoặc quan hệ mơ hồ chuyển vào danh sách cần xem.

Cục Thuế ban hành Quyết định 1233/QĐ-CT cho dữ liệu nghiệp vụ và thông điệp truyền nhận. Quyết định có giai đoạn chuyển tiếp thông điệp 2.1.0 và 2.1.1. SmartLedger nên giữ bộ mẫu theo từng phiên bản tệp và thông điệp để vẫn đọc được hồ sơ lưu từ trước. [Quyết định 1233/QĐ-CT, bản ký của Cục Thuế](https://cdn.thuvienphapluat.vn/uploads/mst/images/MinhThu/29-8-2026/QD-1233-CT.pdf) · [Ví dụ mã thuế đặc biệt của Thuế Lâm Đồng](https://lamdong.gdt.gov.vn/wps/wcm/connect/83ec90bf-459e-4407-9ab6-1a5ca5572013/7813.pdf?MOD=AJPERES#page=2)

## 3. Cách nhập từ nhiều mẫu

| Nguồn | SmartLedger hiện tại | Thiết kế cần mở rộng |
|---|---|---|
| **XML gốc** | Đọc một hóa đơn từ cấu trúc `DLHDon`, `HDon/DLHDon` hoặc lớp bọc `DLieu/HDon/DLHDon`. Có 11 trường đầu hóa đơn, 6 trường dòng hàng, phiên bản và nhóm VAT khi có. | Nhận diện cấu trúc và phiên bản, thêm loại/mẫu số, mã CQT, địa chỉ, chiết khấu, ngoại tệ, quan hệ hóa đơn và trường POS theo mẫu thật. Cấu trúc mới chưa nhận ra phải báo rõ và giữ bản gốc. |
| **PDF có chữ** | Đọc được một số bố cục giống mẫu, với nhãn và giá trị cùng dòng. Dòng hàng hiện cần mẫu phân cách riêng. | Đọc theo mẫu bố cục đã kiểm thử. Xác định khu vực người bán, người mua, bảng hàng và tổng. Xem trước kết quả trên đúng trang để sửa trường thiếu hoặc mơ hồ. |
| **PDF scan hoặc ảnh** | Bộ đọc hiện tại cần lớp chữ trong PDF. | Sau khi có mẫu đại diện, thêm OCR đề xuất giá trị và đánh dấu trường cần đối chiếu. Ưu tiên mã số thuế, số, ngày và tổng tiền. Mỗi lần xác nhận giữ vùng ảnh làm bằng chứng. |
| **Excel chứa hóa đơn** | `.xlsx` mở `Invoices` hoặc sheet đầu, một hóa đơn trên mỗi workbook. Dòng hàng có thể nằm ở `Line items`. Đọc các tiêu đề Việt/Anh đã hỗ trợ. | Xem trước sheet và dòng tiêu đề, đề xuất ghép cột, cho xác nhận và lưu cấu hình theo cửa hàng. Hỗ trợ một dòng một hóa đơn, nhiều dòng hàng dùng chung mã nhóm, hoặc sheet đầu hóa đơn và sheet dòng hàng. Dữ liệu cần có giá trị đọc được, công thức cho người dùng lưu thành giá trị trước khi nhập. |
| **Excel sổ mua hàng để đối chiếu** | Có luồng riêng, tối đa 1.000 dòng. Ghép theo MST người bán, ký hiệu và số, so ngày, tiền tệ và tổng. Các cột bổ sung xem trong chi tiết. | Cho chọn cột và kỳ, giữ số dòng/ô và chỉ rõ khớp, thiếu ở bên nào hoặc lệch trường. Khi đối chiếu bản xuất đã lưu, dùng đúng tập phiên bản của bản đó. |

Mỗi bộ đọc trả về phần đầu, các dòng hàng, nhóm thuế, quan hệ và vị trí dữ liệu. Việc nhập theo lô cần hỗ trợ một tệp Excel liên kết với nhiều hóa đơn, đồng thời một hóa đơn có thể tra về cả XML và PDF. Với Excel, có thể gợi ý `Số HĐ`, `So hoa don` hoặc `Invoice No` là **Số hóa đơn**. Cột `Số chứng từ` có thể là mã nội bộ và cần người dùng xác nhận. Nếu một nhóm có ba dòng hàng và cột tổng hóa đơn lặp lại ba lần, tổng hóa đơn chỉ ghi một lần. Cột ngoài mẫu giữ trong chi tiết để người dùng xem. [Hướng dẫn nhập nhiều dòng cùng hóa đơn của MISA](https://helpv2.meinvoice.vn/kb/toi-muon-nhap-khau-danh-sach-hoa-don-tu-excel-vao-phan-mem-thi-lam-nhu-the-nao/)

Mục tiêu là nhập được các nhóm mẫu phổ biến và cho người dùng xử lý mẫu lạ bằng xem trước, ghép trường hoặc bổ sung thủ công. Tập mẫu đã kiểm thử quyết định mức hỗ trợ theo từng phiên bản. [Bộ đọc hóa đơn](../../register/documents/formats.py) · [Kiểm tra XML](../../register/documents/invoice.py) · [Đối chiếu Excel](../../register/reconciliation/service.py)

## 4. Luồng cho cửa hàng sử dụng hằng tháng

1. **Chọn cửa hàng và kỳ.** Mặc định tháng hiện tại, có thể đổi khoảng ngày. Nhập MST hoặc định danh được xác nhận của cửa hàng một lần. Nếu chỉ bên bán khớp thì gợi ý bán ra. Nếu chỉ bên mua khớp thì gợi ý mua vào. Trường hợp mơ hồ đưa về **Chưa phân loại** để người dùng chọn.
2. **Thả XML, PDF hoặc Excel vào cùng nơi.** Khi là Excel, chọn **Nhập hóa đơn** hoặc **Đối chiếu với sổ ngoài**. Hệ thống cho xem trước sẽ lấy dữ liệu gì. Chủ cửa hàng chỉ cần xác nhận ghép cột khi gặp mẫu mới hoặc có thay đổi.
3. **Xem việc cần xử lý.** Ưu tiên tệp không đọc được, thiếu ngày hoặc tổng, nghi trùng, chênh tiền và hóa đơn liên quan chưa ghép. Mỗi cảnh báo mở được vị trí nguồn. Nhóm chi phí đơn giản cho pilot gồm hàng nhập, mặt bằng, vận chuyển, điện nước/dịch vụ và khác.
4. **Xác nhận và xem tổng.** Chủ cửa hàng có quyền có thể tự xác nhận theo chế độ đang dùng. Trang tổng hợp hiện số lượng và số tiền hóa đơn mua vào, bán ra và số hồ sơ còn chờ, tách theo tiền tệ. Có bộ lọc theo nhà cung cấp, ngày và nhóm. Các tổng được ghi rõ là **theo hóa đơn**. Dòng tiền, công nợ, phí sàn và giá vốn cần dữ liệu phát sinh tương ứng để tính ở luồng khác.
5. **Xuất Excel để bàn giao.** Gói tối thiểu có ba sheet **Tổng hợp kỳ**, **Danh sách hóa đơn** và **Cần rà soát**. Thêm **Chi tiết hàng hóa** khi dữ liệu đủ. Mỗi hàng giữ định danh và đường truy nguồn. Nếu kế toán có sổ riêng, họ có thể đối chiếu với lần xuất đã lưu thay vì phải làm lại từ đầu.

**Ví dụ kỳ mẫu.** Cửa hàng đã xác nhận ba hóa đơn mua vào **1.100.000 + 550.000 + 330.000 = 1.980.000 VND** và một hóa đơn bán ra **3.300.000 VND**. Một PDF trùng với XML của hóa đơn mua đầu tiên được gắn cùng hồ sơ. Một scan **220.000 VND** còn chờ xác nhận hiển thị riêng. Tổng mua đã xác nhận vẫn là **1.980.000 VND**, tổng bán đã xác nhận là **3.300.000 VND**. Kế toán bấm vào từng tổng để xem hồ sơ cấu thành.

Đầu ra này là bảng tổng hợp hóa đơn để chủ cửa hàng theo dõi và bàn giao. Việc xuất sổ kế toán hoặc biểu mẫu thuế theo chế độ của hộ kinh doanh hay doanh nghiệp siêu nhỏ cần phạm vi và nghiệm thu riêng. [Thông tư 152/2025/TT-BTC về kế toán hộ và cá nhân kinh doanh](https://congbao.chinhphu.vn/van-ban/thong-tu-so-152-2025-tt-btc-468714.htm) · [Thông tư 58/2026/TT-BTC về chế độ kế toán doanh nghiệp siêu nhỏ](https://congbao.chinhphu.vn/van-ban/thong-tu-so-58-2026-tt-btc-469663.htm)

## 5. Chia việc để review theo Phase 2

| Bước | Phạm vi bàn giao | Ca nghiệm thu đại diện |
|---|---|---|
| **Chuẩn bị 2C** | Chốt bảng trường, danh sách mẫu và tổng kỳ mong đợi. Dùng một cửa hàng mẫu, giữ dữ liệu thử giả lập hoặc đã ẩn danh phù hợp. | Có XML GTGT, XML bán hàng, POS thiếu bên mua, cặp XML/PDF cùng hóa đơn, hóa đơn nhiều mức thuế và một bộ điều chỉnh/thay thế. |
| **2C · Nhận diện và kiểm số** | Mở rộng XML, nhận diện loại và hướng, chống cộng trùng, tách tiền tệ, giữ liên kết điều chỉnh/thay thế. | Hồ sơ POS thiếu bên mua vẫn xử lý đúng mẫu. XML cùng khóa khác tổng đưa vào rà soát. Bản thay thế không bị cộng chung với bản gốc khi quan hệ đã xác nhận và quy tắc áp dụng yêu cầu loại bản gốc. |
| **2D · Excel và PDF có chữ** | Mở rộng ghép cột Excel, nhóm nhiều dòng, lưu cấu hình và xem trước lỗi từng ô. Thêm PDF có chữ theo bố cục đã kiểm. Bàn giao bảng tổng hợp và đối chiếu theo kỳ. | Hai workbook khác tên/thứ tự cột ra cùng tập hóa đơn sau khi ghép. Tổng lặp trên dòng hàng chỉ tính một lần. Thiếu trang PDF, mất số 0, cột mới và công thức có kết quả xử lý rõ ràng. |
| **2E · Thử một kỳ** | Chủ cửa hàng tự nhập, xử lý ngoại lệ, xác nhận và gửi Excel. Kế toán tra nguồn và đối chiếu. | Mỗi hóa đơn được tính đúng một lần, tổng từng nhóm và tiền tệ khớp bộ số kỳ vọng, các ngoại lệ có lý do. Đo thời gian thao tác và số lần phải sửa ghép cột để chọn mẫu mở rộng. |

Giữ OCR cho mốc 6B theo roadmap. Ưu tiên XML gốc và Excel có cấu trúc để hoàn thành sớm quy trình tổng hợp cho hộ nhỏ. [Roadmap Phase 2](../DEVELOPMENT_ROADMAP.md#mốc-thực-hiện)
