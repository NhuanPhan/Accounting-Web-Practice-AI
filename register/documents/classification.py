from ..models import Document


def infer_direction(invoice, tax_identifier):
    identifier = tax_identifier.strip().replace("-", "")
    if not identifier:
        return Document.Direction.UNKNOWN
    header = invoice["header"]
    buyer_code = header.get("buyer_tax_code") or invoice.get("metadata", {}).get("buyer_identifier", "")
    seller = header.get("seller_tax_code", "").strip().replace("-", "") == identifier
    buyer = buyer_code.strip().replace("-", "") == identifier
    if seller == buyer:
        return Document.Direction.UNKNOWN
    return Document.Direction.SALE if seller else Document.Direction.PURCHASE
