# SmartLedger demo backup

Gói sao lưu chứa ảnh chụp SQLite và các tệp hóa đơn, Excel liên kết. OpenSSL mã hóa gói theo chuẩn CMS với AES-256-GCM. Bạn cần khóa riêng `.pem` đã lưu riêng trên máy nguồn.

## Tải bản sao lưu

```powershell
git clone --single-branch --branch codex/demo-data-backup https://github.com/NhuanPhan/Accounting-Web-Practice-AI.git SmartLedger-backup
cd SmartLedger-backup
```

## Khôi phục trên Windows

Chạy trong thư mục `SmartLedger-backup`. Khi được hỏi, nhập đường dẫn tới bản sao của khóa giải mã. Thao tác tạo thư mục dữ liệu mới trong Local AppData.

```powershell
$openssl = Join-Path $env:ProgramFiles 'Git\usr\bin\openssl.exe'
$key = Read-Host 'Path to the private .pem key'
$target = Join-Path $env:LOCALAPPDATA 'AccountingWebPracticeAI\restored-smartledger.demo-20261201-105256'
$zip = Join-Path $target 'restore.zip'

if (-not (Test-Path -LiteralPath $openssl)) { throw 'Locate OpenSSL from Git for Windows and set $openssl.' }
if (Test-Path -LiteralPath $target) { throw 'That restore folder already exists. Choose a new path.' }
New-Item -ItemType Directory -Path $target -ErrorAction Stop | Out-Null
try {
    & $openssl cms -decrypt -binary -inform DER -in 'smartledger-demo-20261201-105256.zip.cms' -inkey $key -out $zip
    if ($LASTEXITCODE -ne 0) { throw 'Decryption failed. Check the private key.' }
    Expand-Archive -LiteralPath $zip -DestinationPath $target -ErrorAction Stop
} finally {
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip }
}
$env:ACCOUNTING_DATA_DIR = $target
```

Trong cùng cửa sổ PowerShell, chuyển đến thư mục mã nguồn SmartLedger trên nhánh `codex/xml-purchase-register` và chạy `.\run-local.ps1`. Đăng nhập bằng tài khoản có trong bản sao lưu.

Giữ khóa `.pem` trong thiết bị hoặc kho riêng tư. Giữ giá trị `ACCOUNTING_DATA_DIR` ở trên khi khởi động lần sau bằng cửa sổ PowerShell khác.

SHA-256 của tệp mã hóa

```text
4ea054b9d7bdd4305dd1d1906a3a396218ec8f0f97b0c21e7c50258e13e1269c
```
