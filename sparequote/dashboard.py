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


def safe_trace(trace):
    # Defence in depth: never render the configured credential, even if echoed in input.
    import os
    encoded = json.dumps(trace, default=str)
    key = os.getenv("GEMINI_API_KEY")
    if key:
        encoded = encoded.replace(key, "[REDACTED]")
    return json.loads(encoded)
