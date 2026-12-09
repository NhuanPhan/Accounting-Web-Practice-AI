from datetime import date
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from register.documents.invoice import HEADER_LABELS, LINE_LABELS

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = (ROOT / "samples" / "example-invoice.xml").read_bytes()
SAMPLE_PDF_PATH = ROOT / "register" / "static" / "register" / "smartledger-invoice-example.pdf"


def sample_pdf(text=None):
    text = text if text is not None else [
        "Invoice number: 0000456", "Invoice symbol: C26DEMO", "Invoice date: 2026-11-25",
        "Seller tax code: 0000000001", "Seller name: Demo Supplier", "Currency: VND",
        "Subtotal: 100000", "Tax amount: 10000", "Total: 110000",
        "Item: Transport | trip | 2 | 50000 | 100000 | 10%",
    ]
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(("BT /F1 12 Tf 48 750 Td 18 TL " + " T* ".join(f"({line}) Tj" for line in text) + " ET").encode())
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def sample_xlsx(invoice_number="0000789"):
    workbook = Workbook()
    header = workbook.active
    header.title = "Invoices"
    header.append(list(HEADER_LABELS.values()))
    header.append([invoice_number, "C26DEMO", "2026-11-25", "0000000001", "Demo Supplier", "", "",
                   "VND", 100000, 10000, 110000])
    lines = workbook.create_sheet("Line items")
    lines.append(list(LINE_LABELS.values()))
    lines.append(["Transport", "trip", 2, 50000, 100000, "10%"])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def sample_workbook_register(*, changes=None):
    workbook = Workbook()
    workbook.active.title = "Cover"
    workbook.active["A1"] = "Invoice register sample"
    sheet = workbook.create_sheet("Purchase data")
    sheet.append(["November invoices"])
    sheet.append([
        "Seller name", "MST bên bán", "Ký hiệu", "Internal invoice ref", "Ngày lập", "Currency",
        "Tổng tiền trước thuế", "Tiền VAT", "Tổng cộng thanh toán", "Tên hàng", "Số lượng", "Đơn giá", "Thành tiền",
    ])
    sheet.append(["Demo Supplier", "0000000001", "C26DEMO", "0000411", date(2026, 11, 25), "VND",
                  100000, 10000, 110000, "Boxes", 2, 30000, 60000])
    sheet.append(["", "0000000001", "C26DEMO", "0000411", None, "VND",
                  None, None, 110000, "Labels", 1, 40000, 40000])
    sheet.append(["Demo Supplier", "0000000001", "C26DEMO", "0000412", "2026-11-26", "USD",
                  25, 0, 25, "Bags", 5, 5, 25])
    for address, value in (changes or {}).items():
        sheet[address] = value
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def reconciliation_sample_xlsx(currency="USD", *, total=110000):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Invoices"
    sheet.append(["Seller tax code", "Invoice symbol", "Invoice number", "Export date",
                  "Invoice date", "Currency", "Total", "Total Agency"])
    sheet.append(["0000000001", "C26DEMO", "0000123", date(2026, 1, 1),
                  date(2026, 11, 25), currency, total, 250])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
