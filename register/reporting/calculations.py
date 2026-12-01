import re
from collections import defaultdict
from decimal import Decimal, localcontext

from django.utils.translation import gettext_noop

from ..documents.invoice import DECIMAL_PATTERN

PERCENT_RATE = re.compile(r"\d{1,3}(?:[.,]\d{1,8})?\s*%")


def batch_totals(documents, options):
    totals = {}
    with localcontext() as context:
        context.prec = 40
        for document in documents:
            header = document.current["header"]
            currency = header["currency"].upper()
            supplier = header["seller_tax_code"].upper() if options["group_by_supplier"] else ""
            total = totals.setdefault((currency, supplier), {
                "currency": currency, "supplier": supplier, "supplier_name": header["seller_name"],
                "count": 0, "amount": Decimal(0), "subtotal": Decimal(0), "tax": Decimal(0),
            })
            total["count"] += 1
            total["amount"] += Decimal(header["total"])
            if options["include_source_tax"]:
                for key in ("subtotal", "tax"):
                    if not header[key]:
                        total[key] = None
                    elif total[key] is not None:
                        total[key] += Decimal(header[key])
    return [totals[key] for key in sorted(totals)]


def recorded_amount(text):
    return Decimal(text) if text and DECIMAL_PATTERN.fullmatch(text) else None


def complete_sum(values):
    return sum(values, Decimal(0)) if values and None not in values else None


def rate_label(text):
    label = text.strip().upper()
    if PERCENT_RATE.fullmatch(label):
        percent = Decimal(label[:-1].strip().replace(",", ".")).normalize()
        return format(percent, "f") + "%"
    return label


def rate_order(pair):
    currency, rate = pair[0]
    if PERCENT_RATE.fullmatch(rate):
        return currency, 0, Decimal(rate[:-1]), rate
    return currency, 1, Decimal(0), rate


def invoice_check(document, line_sum):
    header = document.current["header"]
    subtotal = recorded_amount(header["subtotal"])
    tax = recorded_amount(header["tax"])
    total = Decimal(header["total"])
    line_gap = line_sum - subtotal if line_sum is not None and subtotal is not None else None
    payment_gap = total - subtotal - tax if subtotal is not None and tax is not None else None
    flags = []
    if subtotal is None or tax is None:
        flags.append(gettext_noop("Missing invoice subtotal or tax"))
    if line_sum is None:
        flags.append(gettext_noop("Missing line amounts"))
    if line_gap:
        flags.append(gettext_noop("Line amounts differ from the invoice subtotal"))
    if payment_gap:
        flags.append(gettext_noop("Subtotal plus tax differs from the stated total."))
    return {"document": document, "header": header, "subtotal": subtotal, "tax": tax,
            "total": total, "line_sum": line_sum, "line_gap": line_gap, "payment_gap": payment_gap,
            "flags": flags}


def batch_accounting(documents):
    suppliers = batch_totals(documents, {"group_by_supplier": True, "include_source_tax": True})
    line_rates, xml_rates = defaultdict(list), defaultdict(list)
    checks = []
    with localcontext() as context:
        context.prec = 40
        for document in documents:
            invoice = document.current
            currency = invoice["header"]["currency"].upper()
            amounts = []
            for line in invoice["lines"]:
                amount = recorded_amount(line["amount"])
                amounts.append(amount)
                line_rates[currency, rate_label(line["tax_rate"])].append(amount)
            checks.append(invoice_check(document, complete_sum(amounts)))

            source = document.extracted
            source_currency = source.get("header", {}).get("currency", "").upper()
            if re.fullmatch(r"[A-Z]{3}", source_currency):
                for row in source.get("vat_breakdown", []):
                    xml_rates[source_currency, rate_label(row["rate"])].append(
                        (recorded_amount(row["subtotal"]), recorded_amount(row["tax"]))
                    )

        line_groups = [
            {"currency": currency, "rate": rate, "count": len(amounts), "amount": complete_sum(amounts)}
            for (currency, rate), amounts in sorted(line_rates.items(), key=rate_order)
        ]
        xml_groups = [
            {"currency": currency, "rate": rate, "subtotal": complete_sum([row[0] for row in amounts]),
             "tax": complete_sum([row[1] for row in amounts])}
            for (currency, rate), amounts in sorted(xml_rates.items(), key=rate_order)
        ]
    return {"suppliers": suppliers, "checks": checks, "line_rates": line_groups, "xml_rates": xml_groups,
            "flagged_count": sum(bool(row["flags"]) for row in checks)}


def calculation_options(company):
    return {"group_by_supplier": company.group_by_supplier, "include_source_tax": company.include_source_tax}
