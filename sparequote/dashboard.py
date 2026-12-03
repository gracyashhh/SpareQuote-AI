"""Dashboard adapters; all catalogue decisions remain in the existing backend."""
import hashlib
import json
from pathlib import Path

from .agent import run_agent
from .catalogue import Catalogue
from .quotation import DemoPolicy, calculate_draft
from .schemas import CustomerRequest, QuotationDraft

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {
    "Q01 · Exact references": "Q01_exact_references.txt",
    "Q02 · Ambiguous cartridge": "Q02_ambiguous_cartridge.txt",
    "Q04 · Mixed stock": "Q04_mixed_stock.txt",
}


def analyse(text):
    catalogue = Catalogue(ROOT / "catalogue.sqlite3")
    try:
        return run_agent(text, catalogue, DemoPolicy(ROOT / "data/demo_policy.json"))
    finally:
        catalogue.close()


def revalidate(result, text):
    """Recompute on each review rerun, without another model request."""
    original = QuotationDraft.model_validate(result["draft"])
    request = CustomerRequest(
        lines=tuple(line.request for line in original.lines), untrusted_text=text,
        suspicious_instructions=original.requires_instruction_acknowledgement,
        discount_requested="Discount request requires commercial review" in original.warnings,
    )
    catalogue = Catalogue(ROOT / "catalogue.sqlite3")
    try:
        return calculate_draft(catalogue, DemoPolicy(ROOT / "data/demo_policy.json"), request)
    finally:
        catalogue.close()


def fingerprint(text, draft):
    return hashlib.sha256((text + "\n" + draft.model_dump_json()).encode()).hexdigest()


def can_approve(draft, source_reviewed, commercial_reviewed, instructions_acknowledged):
    return bool(draft.lines and not draft.partial and draft.eligible_for_staff_approval
                and draft.totals is not None and all(line.status == "ready" for line in draft.lines)
                and source_reviewed and commercial_reviewed
                and (not draft.requires_instruction_acknowledgement or instructions_acknowledged))


def safe_error(result):
    # Same redaction discipline as safe_trace: never render the configured credential.
    import os
    details = {"error": result.get("error"), "error_code": result.get("error_code"),
               "error_type": result.get("error_type")}
    key = os.getenv("GEMINI_API_KEY")
    if key and details["error"]:
        details["error"] = str(details["error"]).replace(key, "[REDACTED]")
    return details


def safe_trace(trace):
    # Defence in depth: never render the configured credential, even if echoed in input.
    import os
    encoded = json.dumps(trace, default=str)
    key = os.getenv("GEMINI_API_KEY")
    if key:
        encoded = encoded.replace(key, "[REDACTED]")
    return json.loads(encoded)


from .reconcile import process_import


def process_upload(import_result):
    """Process an imported file through the bulk pipeline (deterministic first)."""
    catalogue = Catalogue(ROOT / "catalogue.sqlite3")
    try:
        return process_import(import_result, catalogue, DemoPolicy(ROOT / "data/demo_policy.json"))
    finally:
        catalogue.close()


def can_approve_import(draft, report, source_reviewed, commercial_reviewed, instructions_acknowledged):
    """Approval additionally requires a clean row-level reconciliation."""
    return bool(report is not None and report.ok) and can_approve(
        draft, source_reviewed, commercial_reviewed, instructions_acknowledged)


def _csv_cell(value):
    # Neutralise spreadsheet formula injection in exported data.
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def quotation_csv(draft):
    """CSV of a reviewed draft, for the staff-approved download. The backend
    draft itself remains export-disabled; this is a staff-side copy only."""
    import csv
    import io
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Source ID", "Reference", "Product", "SKU", "Quantity",
                     "Unit price ex VAT (GBP)", "Line total ex VAT (GBP)", "Status"])
    for line in draft.lines:
        product = line.match.product
        source_id = line.request.source[len("file:"):] if line.request.source.startswith("file:") else line.request.source
        writer.writerow([
            _csv_cell(source_id), _csv_cell(line.request.reference or ""),
            _csv_cell(product.name if product else "Unresolved"), _csv_cell(product.sku if product else ""),
            line.quantity if line.quantity is not None else "",
            f"{product.unit_price_ex_vat_gbp:.2f}" if product else "",
            f"{line.line_total_ex_vat:.2f}" if line.line_total_ex_vat is not None else "",
            line.status.value])
    if draft.totals:
        writer.writerow([])
        writer.writerow(["Subtotal ex VAT (GBP)", f"{draft.totals.subtotal_ex_vat:.2f}"])
        writer.writerow(["VAT (GBP)", f"{draft.totals.vat:.2f}"])
        writer.writerow(["Total inc VAT (GBP)", f"{draft.totals.total_inc_vat:.2f}"])
    return out.getvalue()
