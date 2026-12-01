from collections import defaultdict
from decimal import Decimal, localcontext
import re

from django.utils.translation import gettext_noop

from .calculations import complete_sum, recorded_amount

VALUE = "value"
QUANTITY = "quantity"
METHODS = {
    VALUE: gettext_noop("By line value"),
    QUANTITY: gettext_noop("By quantity"),
}


class InvalidAllocation(ValueError):
    pass


def split_charge(charge, weights, currency):
    precision = max(0 if currency == "VND" else 2, -charge.normalize().as_tuple().exponent)
    units = int(charge.scaleb(precision))
    weight_units = [int(weight.scaleb(8)) for weight in weights]
    total_weight = sum(weight_units)
    shares, remainders = map(list, zip(*(divmod(units * weight, total_weight) for weight in weight_units)))
    for index in sorted(range(len(shares)), key=remainders.__getitem__, reverse=True)[:units - sum(shares)]:
        shares[index] += 1
    return [Decimal(share).scaleb(-precision) for share in shares]


def purchase_cost(invoice, parameters):
    currency = invoice["header"]["currency"].upper()
    if parameters["currency"] != currency or not re.fullmatch(r"[A-Z]{3}", currency):
        raise InvalidAllocation(gettext_noop("Confirm the invoice currency before saving the allocation."))

    subtotal = recorded_amount(invoice["header"]["subtotal"])
    charge = Decimal(parameters["charge"])
    lines = invoice["lines"]
    with localcontext() as context:
        context.prec = 40
        amounts = [recorded_amount(line["amount"]) for line in lines]
        if charge:
            if not lines or None in amounts:
                raise InvalidAllocation(gettext_noop("Complete the amount on each invoice line before allocating a cost."))
            weights = amounts
            if parameters["method"] == QUANTITY:
                weights = [recorded_amount(line["quantity"]) for line in lines]
            if None in weights or min(weights) < 0 or not sum(weights):
                raise InvalidAllocation(gettext_noop("The allocation basis needs nonnegative values and a positive total."))
            if parameters["method"] == QUANTITY:
                units = {line["unit"].strip().casefold() for line, weight in zip(lines, weights, strict=True) if weight}
                if len(units) != 1 or "" in units:
                    raise InvalidAllocation(gettext_noop("Quantity allocation requires the same unit on all lines with a quantity."))
            shares = split_charge(charge, weights, currency)
        else:
            shares = [Decimal(0)] * len(lines)
        rows = [
            {"number": number, "description": line["description"], "amount": amount, "share": share,
             "cost": amount + share if amount is not None else None}
            for number, (line, amount, share) in enumerate(zip(lines, amounts, shares, strict=True), start=1)
        ]
        return {"subtotal": subtotal, "charge": charge, "total": subtotal + charge if subtotal is not None else None,
                "rows": rows}


def document_cost(document):
    parameters = document.costing
    if not parameters:
        return None
    report = {"document": document, "parameters": parameters, "method": METHODS[parameters["method"]]}
    try:
        report.update(purchase_cost(document.current, parameters))
    except InvalidAllocation as error:
        report["error"] = str(error)
    return report


def batch_costing(documents):
    results = [result for document in documents if (result := document_cost(document))]
    groups = defaultdict(list)
    for result in results:
        data = result["parameters"]
        groups[data["target"], data["category"].casefold(), data["currency"]].append(result)
    with localcontext() as context:
        context.prec = 40
        totals = [
            {"target": target, "category": rows[0]["parameters"]["category"], "currency": currency, "count": len(rows),
             "subtotal": complete_sum([row.get("subtotal") for row in rows]),
             "charge": complete_sum([row.get("charge") for row in rows]),
             "total": complete_sum([row.get("total") for row in rows])}
            for (target, _, currency), rows in sorted(groups.items())
        ]
    return {"totals": totals, "invoices": results}
