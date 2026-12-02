INVOICE_COLUMNS_VI = {
    "number": "Số hóa đơn",
    "symbol": "Ký hiệu hóa đơn",
    "date": "Ngày hóa đơn",
    "seller_tax_code": "Mã số thuế bên bán",
    "seller_name": "Tên bên bán",
    "buyer_tax_code": "Mã số thuế bên mua",
    "buyer_name": "Tên bên mua",
    "currency": "Tiền tệ",
    "subtotal": "Tổng tiền trước thuế",
    "tax": "Tiền thuế",
    "total": "Tổng thanh toán",
}

LINE_COLUMNS_VI = {
    "description": "Tên hàng hóa, dịch vụ",
    "unit": "Đơn vị tính",
    "quantity": "Số lượng",
    "unit_price": "Đơn giá",
    "amount": "Thành tiền",
    "tax_rate": "Thuế suất (theo nguồn)",
}


def column_keys(*label_sets):
    return {label.casefold(): key for labels in label_sets for key, label in labels.items()}
