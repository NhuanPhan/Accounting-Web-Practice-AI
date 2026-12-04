# Quy tắc SmartLedger automation

## Chọn mức kiểm thử

- Dùng Django cho quy tắc tiền, workbook, xác thực biểu mẫu, quyền, cách ly công ty và lưu dữ liệu. Dùng Playwright cho hành vi thấy được trong trình duyệt, luồng thao tác, tải tệp và giao diện.
- Một testcase tập trung vào một kết quả nghiệp vụ. Đặt ca thành công, ca lỗi và hồi quy cạnh suite của tính năng. Dùng fixture hoặc helper cho bước chuẩn bị lặp lại.
- Mỗi ca phải chạy được độc lập trong suite. Tạo dữ liệu riêng với tên xác định hoặc duy nhất. Giữ browser context riêng và dùng điều kiện quan sát được để chờ như URL, thông báo hoặc trạng thái nút.

## Đặt tên và lưu bằng chứng

- Đặt testcase trong thư mục nghiệp vụ tương ứng. Fixture và helper phục vụ nhiều module nằm trong `support/` hoặc `fixtures/` chung.
- Tệp Django dùng `django/<module>/test_<feature>.py`. Dùng tên ngắn diễn tả hành vi như `test_expired_invitation_is_rejected`.
- Tệp browser dùng `browser/suites/<module>/<feature>.test.cjs`. Tên hiển thị gồm mã `<MODULE>-<nn>` và một hành vi ngắn. Giữ mã khi đổi tên mô tả và tránh dùng lại mã của ca đã bỏ.
- Ảnh trình duyệt dùng `<MODULE>-<nn>--<checkpoint>.png`. Chọn checkpoint cho kết quả cần kiểm tra, ví dụ `approved` hoặc `validation-error`. Một ca có thể có nhiều checkpoint.
- Dùng tệp, tài khoản và workbook giả lập. Không commit DB, phiên, ảnh thật, bí mật hay thư mục kết quả. Ảnh và log được lưu theo từng lượt chạy CI.
- Cập nhật [coverage](COVERAGE.md) khi thêm hoặc di chuyển testcase. Với regression, ghi hành vi cũ bị lỗi trong mô tả PR và chỉ đúng mã ca.

## Tham khảo

- [Django · Tổ chức và chạy test](https://docs.djangoproject.com/en/5.2/topics/testing/overview/)
- [Playwright · Ca độc lập và kiểm tra hành vi người dùng](https://playwright.dev/docs/best-practices)
- [npm · Cài dependencies từ lockfile trên CI](https://docs.npmjs.com/cli/v11/commands/npm-ci/)
