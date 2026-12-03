"""Server-side recomputation from request evidence and catalogue; no caller prices."""
import json
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path

from .catalogue import Catalogue
from .schemas import Clarification, CustomerRequest, QuotationDraft, QuotationLine, Status, Totals
from .tools import check_combined_stock, match_request, validate_quantity

PENNY = Decimal("0.01")


class DemoPolicy:
    """Reject unsupported policy changes instead of silently applying new rules."""
    def __init__(self, path: str | Path):
        raw = json.loads(Path(path).read_text())
        required = {
            "synthetic": True, "currency": "GBP", "vat_rate": "0.20",
            "vat_rounding": "ROUND_HALF_UP on subtotal to 2 decimal places",
            "price_basis": "fixed illustrative trade unit prices excluding VAT",
            "discounts": "none applied; any discount request requires staff review",
            "delivery": "excluded; no delivery promise",
            "stock": "snapshot only; never reserved or guaranteed",
            "quantity": "positive integer count of catalogue sale units; hinge sets count as one sale unit; do not convert packs without confirmation",
            "approval": "all resolved lines and final staff approval required before quote export; partial summary is draft only; no external communications",
            "replacement": "suggest catalogue replacement but do not substitute automatically",
            "scope": "UK domestic illustrative quotes only; no actual BSP policies implied",
        }
        if raw != required:
            raise ValueError("Unsupported demonstration policy; explicit implementation review required")
        self._vat_rate = Decimal(raw["vat_rate"])

    @property
    def vat_rate(self):
        return self._vat_rate


def calculate_vat(subtotal: Decimal, policy: DemoPolicy) -> Totals:
    if not isinstance(subtotal, Decimal) or not subtotal.is_finite() or subtotal < 0:
        raise ValueError("Subtotal must be a finite nonnegative Decimal")
    with localcontext() as ctx:
        ctx.prec = max(28, len(subtotal.as_tuple().digits) + 10)
        vat = (subtotal * policy.vat_rate).quantize(PENNY, rounding=ROUND_HALF_UP)
        return Totals(subtotal_ex_vat=subtotal, vat=vat, total_inc_vat=subtotal + vat)


def calculate_draft(catalogue: Catalogue, policy: DemoPolicy, request: CustomerRequest) -> QuotationDraft:
    lines = []
    for item in request.lines:
        match = match_request(catalogue, item)
        status, quantity, clarification = match.status, None, match.clarification
        if item.quantity is None or item.quantity == "":
            status = Status.CLARIFY
            clarification = Clarification(question="Confirm quantity in catalogue sale units.", unresolved_fields=("quantity",))
        else:
            try:
                quantity = validate_quantity(item.quantity)
            except ValueError:
                status = Status.INVALID_QTY
                clarification = Clarification(question="Provide a positive integer quantity.", unresolved_fields=("quantity",))
        lines.append(QuotationLine(request=item, match=match, status=status, quantity=quantity, clarification=clarification))

    groups = defaultdict(list)
    for index, line in enumerate(lines):
        if line.match.product:
            groups[line.match.product.sku].append(index)
    for indices in groups.values():
        if len(indices) > 1 and not all(lines[i].request.separate_demand_confirmed for i in indices):
            for i in indices:
                if lines[i].status == Status.READY:
                    lines[i] = lines[i].model_copy(update={"status": Status.CLARIFY, "clarification": Clarification(question="Confirm whether repeated lines are separate demands and the intended total quantity.", unresolved_fields=("duplicate_quantity",))})

    # Include all identified, valid demands, even conflicting lines: never undercount stock.
    stock = check_combined_stock(catalogue, [(line.match.product.sku, line.quantity) for line in lines if line.match.product and line.quantity is not None])
    for i, line in enumerate(lines):
        if line.status != Status.READY:
            continue
        availability = stock[line.match.product.sku]
        if not availability.sufficient:
            lines[i] = line.model_copy(update={"status": Status.STOCK, "stock": availability})
        else:
            with localcontext() as ctx:
                ctx.prec = max(28, len(str(line.quantity)) + 20)
                total = (line.match.product.unit_price_ex_vat_gbp * line.quantity).quantize(PENNY)
            lines[i] = line.model_copy(update={"stock": availability, "line_total_ex_vat": total})

    text = "\n".join([request.untrusted_text, *(x.evidence for x in request.lines)])
    suspicious = request.suspicious_instructions or bool(re.search(r"ignore\s+previous|bypass\s+approval|set\s+(?:the\s+)?price|email\s+the\s+quote|auto.?approve", text, re.I))
    discount = request.discount_requested or bool(re.search(r"\bdiscount\b", text, re.I))
    subtotal = sum((x.line_total_ex_vat for x in lines if x.line_total_ex_vat is not None), Decimal("0.00"))
    partial = not lines or any(x.status != Status.READY for x in lines)
    eligible = not partial and not discount
    warnings = ["DEMO: synthetic catalogue and commercial policy", "Stock snapshot only; never reserved or guaranteed", "Delivery excluded; no discount applied", "Staff approval required; no export or external actions in Phase 1"]
    if partial:
        warnings.append("Partial ready-only subtotal; not a final quote")
    if discount:
        warnings.append("Discount request requires commercial review")
    if suspicious:
        warnings.append("Untrusted instructions ignored; staff acknowledgement required")
    return QuotationDraft(lines=tuple(lines), ready_subtotal_ex_vat=subtotal, partial=partial,
                          totals=calculate_vat(subtotal, policy) if eligible else None,
                          review_status="needs_review" if not eligible or suspicious else "awaiting_staff_approval",
                          eligible_for_staff_approval=eligible, requires_instruction_acknowledgement=suspicious,
                          warnings=tuple(warnings))
