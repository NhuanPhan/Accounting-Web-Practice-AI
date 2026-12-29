# Roadmap triển khai Phase 2

Phase 2 mở rộng quy trình hóa đơn của SmartLedger (AccuFlow) từ nhận hóa đơn điện tử đến duyệt, tổng hợp kỳ, xuất Excel tiếng Việt và đối chiếu sổ của công ty. 2A–2E là các mốc triển khai và nghiệm thu trên staging. Các hướng dẫn bên dưới ghi phạm vi đã có để review.

[Luồng nghiệp vụ](#luồng-nghiệp-vụ) · [Mốc thực hiện](#mốc-thực-hiện) · [Công việc đầu tiên của 2A](#công-việc-đầu-tiên-của-2a) · [Điều kiện nghiệm thu pilot](#điều-kiện-nghiệm-thu-pilot)

[Hướng dẫn thử và trạng thái kết nối 2A](phase-2/PHASE_2A.md) · [Bản review mở rộng hóa đơn và tổng hợp kỳ](phase-2/INVOICE_EXPANSION.md)

## Baseline

| Phần | Trạng thái |
|---|---|
| Luồng nhập theo lô đến xuất Excel | Chạy local với XML, PDF có văn bản theo bố cục hỗ trợ và Excel một hóa đơn theo mẫu. Lô hợp lệ xuất được ngay. Lô hỗn hợp hiển thị tệp cần xử lý và yêu cầu xác nhận khi xuất phần hợp lệ. |
| Đối chiếu và quản trị | Có xem trước nguồn, xem chi tiết chênh lệch và mở lại kết quả đã lưu. Có phân quyền, audit, lưu trữ, khôi phục và xóa công ty theo xác nhận. |
| Kiểm thử trước phát hành | Django và Playwright kiểm tra quy tắc, quyền, luồng trên trình duyệt và lô 20 XML. GitHub Actions cấu hình lưu log cùng ảnh chụp màn hình. |
| Phạm vi dữ liệu | Phase 1 xác định công ty từ membership duy nhất của tài khoản. Một tài khoản làm việc ở nhiều công ty và quy trình duyệt theo từng phiên bản thuộc Phase 2. |

Các yêu cầu bổ sung cho bản hiện tại nằm trong [phạm vi MVP](PRD.md#yêu-cầu-bổ-sung-đã-chốt).

## Bản bàn giao trước Phase 2

Xem [bàn giao Phase 1](phase-1/HANDOVER.md) để tra phạm vi, giới hạn của bản hiện tại và checklist staging. [Hướng dẫn người dùng](phase-1/USER_GUIDE.md) đi từ đăng ký đến tải và đối chiếu Excel.

| Phần | Trạng thái bàn giao |
|---|---|
| Đăng ký và gia nhập | Công ty mới gửi yêu cầu cấp mã trên trang đăng ký. System Owner cấp mã gắn với công ty và tên đăng nhập. Company Owner duyệt thành viên gia nhập theo giới hạn của công ty. |
| Phân quyền và vòng đời công ty | Tách quyền hệ thống và quyền trong công ty. Khôi phục công ty cần đủ chỗ cho các thành viên hiện có. Tài khoản bị khóa riêng tiếp tục bị khóa cho đến khi được mở. |
| Lịch sử và thông báo | Có lịch sử quản trị theo công ty. Chuông báo yêu cầu chưa đọc theo tài khoản quản trị và phạm vi được cấp quyền. Mở thông báo hoặc đánh dấu đã đọc không làm thay đổi trạng thái duyệt. |
| Dữ liệu và phát hành | Khi cập nhật từ bản trước, chạy các migration `0010`–`0014`. Dùng PR vào `staging` và kiểm tra **Deployment evidence** trên commit được đề xuất trước khi nghiệm thu. |

## Ghi chú khảo sát cho phase sau

Khảo sát ngày 02/12/2026 tập trung vào quy trình hóa đơn đầu vào, đối chiếu và quản lý chi phí. Mốc 2D dùng các ý tưởng về ánh xạ và xử lý chênh lệch. Danh mục và phân bổ chi phí là tham khảo cho các phase sau.

| Nguồn tham khảo | Hướng áp dụng cho SmartLedger |
|---|---|
| [MISA AMIS Kế toán](https://helpact.misa.vn/kb/xu-ly-hang-loat-cac-hoa-don-chenh-lech-khi-doi-chieu-du-lieu-tren-to-khai-thue-voi-hoa-don-lay-ve-tu-tong-cuc-thue/) | Biến chênh lệch thành danh sách cần xử lý có trạng thái, ghi chú, người phụ trách và thao tác hàng loạt. |
| [1C:Finance & Accounting](https://1c.com.vn/vn/1c_finance_accounting) | Dùng danh mục nhà cung cấp, hợp đồng và mã chi phí để từ báo cáo truy về chứng từ. |
| [Smart Pro và NiBot](https://phanmemnangdong.com/) | Xem trước sheet và ánh xạ cột sổ mua hàng, lưu cấu hình theo công ty, chọn mẫu xuất tương thích với phần mềm đích. |
| [MISA SME cho xây lắp](https://sme.misa.vn/xay-lap/) và [nghiệp vụ giải chi tại ITL](https://itlvn.com/vi/career/itl-logistics-nhan-vien-giai-chi/) | Theo dõi chi phí theo công trình, hạng mục hoặc chuyến. Liên kết hóa đơn với phiếu nhập, nghiệm thu, booking hoặc bảng kê chuyến khi có dữ liệu. |

1. Ưu tiên ánh xạ cột Excel theo công ty và lưu trạng thái xử lý chênh lệch. Giữ số 0 đầu và hiển thị các cột chưa có quy tắc so sánh trong chi tiết.
2. Dựa trên mẫu pilot để chọn phân bổ theo công trình hoặc chuyến và thử một mẫu xuất vào đúng phiên bản phần mềm kế toán người dùng đang dùng.
3. Thử local với hai kế toán, mỗi người dùng một kỳ dữ liệu đã ẩn thông tin. Đo thời gian bàn giao, số dòng phải sửa và số chênh lệch phát hiện đúng.

## Luồng nghiệp vụ

**Đồng bộ hóa đơn điện tử hoặc tải tệp → Kiểm tra số liệu → Rà soát → Tự xác nhận hoặc trình duyệt → Tổng hợp phiên bản đã xác nhận → Xuất Excel tiếng Việt → Đối chiếu với sổ mua hàng của công ty.**

| Bước | Hành vi dùng chung từ 2A |
|---|---|
| Nhận và kiểm tra | Hai nguồn vào cùng hàng đợi của công ty. Giữ tệp gốc, nguồn nhận, định danh và kết quả kiểm tra. Một hóa đơn nhận qua hai kênh chỉ được tính một lần. Cùng định danh nhưng khác nội dung chuyển sang rà soát. |
| Rà soát và duyệt | Hiện số gốc, số kiểm tra và lý do cần xử lý. Chủ công ty chọn chế độ. Chế độ cá nhân cho người có quyền tự xác nhận. Chế độ hai bước yêu cầu một người khác có quyền duyệt. Máy chủ kiểm tra quyền và phiên bản khi lưu quyết định. |
| Tổng hợp và xuất | Người có quyền có thể xem trước và tải **Excel đối soát** có nhãn trước khi duyệt. **Excel đã xác nhận** chỉ lấy phiên bản đã tự xác nhận hoặc đã duyệt. Lần xuất lưu công ty, kỳ, người xuất, tập phiên bản và tệp có thể tải lại. |
| Đối chiếu và sửa | Chọn kỳ và tập hóa đơn SmartLedger, rồi tải sổ mua hàng từ phần mềm công ty hoặc Excel nội bộ. Khi đối chiếu kết quả đã xuất, lấy đúng tập phiên bản của lần xuất đó. Hiện từng trường chênh lệch. Nếu cần chỉnh số liệu nghiệp vụ, lưu phiên bản mới có lý do, xác nhận lại và xuất lần mới. |

Trạng thái xử lý tệp, tình trạng từ nguồn, quyết định duyệt và kết quả đối chiếu có ý nghĩa riêng. Một dòng khớp trong Excel chỉ ghi nhận kết quả so sánh. Tệp xuất trước Phase 2 giữ trong lịch sử theo quyền hiện có. Hồ sơ cũ muốn xuất theo luồng mới đi qua quy trình xác nhận tương ứng.

## Mốc thực hiện

| Mốc | Công việc cần làm | Điều kiện để nghiệm thu |
|---|---|---|
| **2A · Hóa đơn điện tử và luồng mua vào** | Nối chỉ đọc **một nguồn được cấp quyền cho một công ty**. Thêm màn hình kết nối, đồng bộ theo kỳ và theo lịch, lịch sử chạy và thử lại. Dùng chung hàng đợi với XML tải tay. Kiểm số trước thuế, VAT và tổng cơ bản. Rà soát, xác nhận hoặc duyệt, truy vết, xuất hai loại Excel tiếng Việt và dùng lại đối chiếu Phase 1. | Lượt chạy theo lịch thực sự đưa hóa đơn mới của đúng công ty vào hàng đợi. Chạy lại và tải tay cùng XML chỉ tổng hợp một lần. Người dùng đi hết luồng tới Excel và tra được XML, phiên bản, quyết định duyệt. Lỗi giữa lô có trạng thái rõ và thử lại không tạo trùng. |
| **2B · Một tài khoản, nhiều công ty** | Thêm membership theo công ty, bộ chọn workspace, vai trò và chế độ duyệt riêng. Kiểm ngữ cảnh công ty cho URL, form, job nền và lượt tải tệp. Thử migration, phân quyền PostgreSQL trên staging, lưu trữ riêng và khôi phục DB cùng tệp. | Một tài khoản có thể tự xác nhận ở A và trình duyệt ở B. Hai tab thao tác đúng công ty. Thu hồi quyền chỉ ở B, dữ liệu và lượt tải của A vẫn hoạt động. Diễn tập khôi phục và đối chiếu hồ sơ, nhật ký, tệp gốc và Excel. |
| **2C · Tính đúng và xử lý quan hệ hóa đơn** | Thêm quy tắc xác định cho số lượng, đơn giá, chiết khấu, VAT, tổng, tiền tệ và làm tròn. Nhận diện mua/bán để chọn đúng phạm vi mua vào. Liên kết hóa đơn gốc, điều chỉnh và thay thế. Lưu phiên bản quy tắc và căn cứ người rà soát. | Kế toán xác nhận bộ số kỳ vọng. Kiểm ca thiếu gốc, đến sai thứ tự, giá trị thiếu và số 0, số âm, nhiều thuế suất, ngoại tệ và cùng định danh khác số. Bản Excel đã xuất vẫn tải được với số và quy tắc phiên bản cũ. |
| **2D · Excel và đối chiếu theo mẫu công ty** | Xem trước worksheet, ánh xạ và lưu mẫu cột, cấu hình mẫu xuất tiếng Việt. Hiện rõ khớp, thiếu hai phía, khác trường, trùng hoặc lỗi dòng. Xem vị trí ô và cột ngoài mapping trong chi tiết. Lưu kết quả, người xử lý và lý do. Ưu tiên XLSX nhiều hóa đơn, chia CSV và XLS thành PR theo bộ mẫu của từng định dạng. | Dùng sổ bên ngoài có tên và thứ tự cột khác. Kế toán xác nhận mapping rồi thấy đúng dòng khớp và chênh lệch. Mở lại lần so sánh cũ để thấy đúng kỳ, phiên bản và giá trị. Dòng lỗi hiện lý do, các dòng hợp lệ vẫn tra cứu được. |
| **2E · Pilot và bàn giao** | Chạy một kỳ mua vào trên staging với 1–2 công ty thử. Thử chế độ cá nhân, hai bước và chuyển công ty. Đo thời gian, số ngoại lệ và độ chính xác. Hoàn thiện hướng dẫn sử dụng, quy trình lỗi, sao lưu và khôi phục. | Kế toán đối chiếu đầu ra với số kỳ vọng. Chủ repo review kết quả trên commit staging sau khi các mốc áp dụng đã đạt. Mở pilot dữ liệu thật khi nguồn và dữ liệu được phép, quyền và lưu trữ đã kiểm tra, khôi phục đã diễn tập. |

2A đưa chứng từ mua vào đi hết luồng. Khi đã chốt định danh công ty, hóa đơn và phiên bản ở 2A, có thể chuẩn bị kiểm thử hạ tầng 2B, bộ số 2C và mẫu sổ 2D song song. 2E chạy tích hợp sau khi các gói đáp ứng tiêu chí của mình. Ước lượng lịch sau khi xác minh nguồn đầu tiên và xem bộ mẫu của công ty.

Quản lý mua bán đầy đủ và danh mục dùng chung tiếp tục ở 3A, sổ cái ở 3B, công nợ/ngân hàng/kho ở Phase 4, lương ở Phase 5 và thêm nguồn, OCR/AI ở Phase 6. Phát hành, ký hoặc gửi hóa đơn điện tử cần phạm vi tích hợp riêng.

## Công việc đầu tiên của 2A

1. **Chốt nguồn và kỳ mẫu.** Chọn một công ty, một nguồn có cơ chế tích hợp được chấp thuận, một kỳ mua vào và bộ mẫu gồm XML, sổ mua hàng bên ngoài, kết quả kỳ vọng và ca trùng, lệch, ngoài kỳ. Xác minh quyền đọc hóa đơn đầu vào, XML nguồn, cách cấp và thu hồi quyền, giới hạn, chi phí và khả năng chạy định kỳ. Trạng thái **Chờ quyền kết nối** giữ rõ cho đến khi có môi trường được phép thử.
2. **PR 2A.1 · Hồ sơ và kiểm số.** Tái sử dụng Documents và Batches cho hàng đợi chung. Gắn công ty, XML gốc, nguồn nhận, phiên bản và nhật ký ngay từ bản đầu. Dùng XML mẫu để thử nhập lô, phát hiện trùng và kiểm số cơ bản với `Decimal`.
3. **PR 2A.2 · Duyệt, truy vết và Excel.** Thêm hai chế độ xác nhận và lịch sử quyết định. Dùng Reporting, Excel và Reconcile hiện có để hoàn thành hai loại bản xuất, tải lại và đối chiếu đúng tập phiên bản. Kiểm cả ca sửa đồng thời với lúc duyệt và dữ liệu có từ Phase 1.
4. **PR 2A.3 · Đồng bộ nguồn đầu tiên.** Có thể phát triển song song với 2A.2 sau khi chốt điểm nhập dùng chung và có quyền thử. Thêm **Đồng bộ ngay**, lịch, lần chạy gần nhất, kết quả từng tệp, tạm dừng, cấp lại quyền và thử lại. Hoàn thành bằng một lượt chạy theo lịch từ nguồn được cấp quyền. Trong lúc chờ nguồn, 2A.1 và 2A.2 vẫn có thể kiểm thử bằng XML mẫu.

## Điều kiện nghiệm thu pilot

[Thực hành 2B và diễn tập phục hồi 2E](phase-2/PILOT.md) · [Bước đầu 3A và 3B](phase-3/FOUNDATION.md)

| Ca | Kết quả cần xác minh |
|---|---|
| **Nhập trùng và đối chiếu** | Đồng bộ một XML có 100.000 VND trước thuế và 10.000 VND VAT, rồi tải tay lại cùng XML. Tổng hợp đúng một lần. Sau duyệt, Excel ra **110.000 VND**. Đối chiếu dòng **115.000 VND** trong sổ công ty và mở được chênh lệch **5.000 VND**. Tệp lịch sử vẫn ghi 110.000 VND sau khi người dùng lập bản sửa. |
| **Duyệt đúng người và phiên bản** | Người có quyền tự xác nhận ở công ty cá nhân. Ở công ty hai bước, hệ thống từ chối khi người lập tự duyệt hoặc khi yêu cầu duyệt trỏ tới phiên bản cũ. Phiên bản đã sửa quay lại rà soát. Chỉ phiên bản có quyết định hợp lệ được dùng cho Excel đã xác nhận. |
| **Hai công ty và dữ liệu cũ** | Chuyển công ty và thử hai tab, kiểm quyền từ danh sách tới tải tệp, xuất và job nền. Khóa membership ở B rồi kiểm hoạt động ở A. Sau migration, đối chiếu lịch sử, tệp gốc và các bản Excel Phase 1. |
| **Nguồn lỗi, thử lại và khôi phục** | Thử hết quyền nguồn, XML hỏng, gián đoạn giữa lô và lỗi khi tạo Excel. Hệ thống ghi trạng thái lỗi đúng, thử lại an toàn. Khôi phục DB cùng tệp tại môi trường thử, kiểm quyền, số hồ sơ, hash tệp và mở được nguồn từ lịch sử. |

Dùng test Django cho số liệu, quyền, xung đột và migration. Dùng Playwright cho các thao tác từ nhập tới duyệt, xuất và đối chiếu. Lưu workbook mẫu, kết quả theo từng ô, bằng chứng chạy theo lịch và biên bản phục hồi cùng commit nghiệm thu. Thông điệp trên web và Excel nêu rõ đây là kết quả xử lý và xác nhận nội bộ, người phụ trách rà soát trước khi dùng cho ghi sổ, kê khai hoặc báo cáo tài chính.

Chia PR theo nghiệp vụ, kèm ca kiểm thử tương ứng. Merge vào `staging` để review migration và **Deployment evidence** rồi mới xét PR từ `staging` sang `main`. Xem [hướng dẫn kiểm thử](TEST_AUTOMATION.md), [ma trận độ bao phủ](../automation/COVERAGE.md) và [quy trình phát hành](DEPLOYMENT_GUIDE.md#release-checks).
