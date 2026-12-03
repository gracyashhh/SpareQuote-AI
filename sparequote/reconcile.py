"""Bulk pipeline: deterministic-first processing of imported rows, with
row-level reconciliation between the source file and the resulting draft.

Rows with a product reference are priced and matched deterministically by the
existing engine. Gemini is used only for description-only rows, in one bounded
call, and never determines prices or approval. Every source row must appear
exactly once in the processed results; discrepancies block approval.
"""
from collections import Counter
from dataclasses import dataclass

from .agent import run_agent
from .catalogue import norm
from .quotation import calculate_draft
from .schemas import CustomerRequest, QuotationDraft, RequestLine


@dataclass(frozen=True)
class Reconciliation:
    source_rows: int
    accounted: int
    verified_matches: int
    unresolved: int
    missing_ids: tuple[str, ...] = ()
    duplicate_ids: tuple[str, ...] = ()
    invented_ids: tuple[str, ...] = ()
    quantity_mismatches: tuple[str, ...] = ()
    reference_mismatches: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def ok(self):
        return (self.accounted == self.source_rows and not self.missing_ids and not self.duplicate_ids
                and not self.invented_ids and not self.quantity_mismatches and not self.reference_mismatches)


def reconcile(rows, draft, notes=()):
    """Compare the draft's lines against the imported source rows, by source ID."""
    source = {row.source_id: row for row in rows}
    seen, by_id = [], {}
    for line in draft.lines:
        marker = line.request.source
        if not marker.startswith("file:"):
            continue
        source_id = marker[len("file:"):]
        seen.append(source_id)
        by_id.setdefault(source_id, line)
    counts = Counter(seen)
    quantity_mismatches, reference_mismatches = [], []
    for source_id, line in by_id.items():
        row = source.get(source_id)
        if row is None:
            continue
        if isinstance(row.quantity, int) and line.quantity != row.quantity:
            quantity_mismatches.append(source_id)
        if row.reference and (not line.request.reference or norm(row.reference) != norm(line.request.reference)):
            reference_mismatches.append(source_id)
    accounted_ids = set(seen) & set(source)
    ready = sum(1 for source_id in accounted_ids if by_id[source_id].status == "ready")
    return Reconciliation(
        source_rows=len(source),
        accounted=len(accounted_ids),
        verified_matches=ready,
        unresolved=len(accounted_ids) - ready,
        missing_ids=tuple(sorted(set(source) - set(seen))),
        duplicate_ids=tuple(sorted(sid for sid, count in counts.items() if count > 1)),
        invented_ids=tuple(sorted(set(seen) - set(source))),
        quantity_mismatches=tuple(sorted(quantity_mismatches)),
        reference_mismatches=tuple(sorted(reference_mismatches)),
        notes=tuple(notes),
    )


def process_import(import_result, catalogue, policy, *, agent_runner=None):
    """Process imported rows into (draft, reconciliation, agent_result|None).

    Distinct rows of a purchase list are separate order lines by construction,
    so the application (never the model) confirms separate demand for them,
    which is what enables the engine's combined stock validation.
    """
    rows = import_result.rows
    lines_by_id, interpret = {}, []
    for row in rows:
        if row.reference:
            lines_by_id[row.source_id] = RequestLine(
                evidence=row.text, source=f"file:{row.source_id}", quantity=row.quantity,
                reference=row.reference, description=row.description, separate_demand_confirmed=True)
        else:
            interpret.append(row)
    agent_result, notes = None, []
    if interpret:
        text = "\n".join(row.text for row in interpret)
        agent_result = (agent_runner or run_agent)(text, catalogue, policy)
        claimed = {}
        if agent_result.get("status") == "success" and agent_result.get("draft"):
            agent_draft = QuotationDraft.model_validate(agent_result["draft"])
            for agent_line in agent_draft.lines:
                for row in interpret:
                    if row.source_id not in claimed and agent_line.request.evidence and agent_line.request.evidence in row.text:
                        claimed[row.source_id] = agent_line.request.model_copy(
                            update={"source": f"file:{row.source_id}", "separate_demand_confirmed": True})
                        break
        else:
            notes.append("Automatic interpretation was unavailable for description-only rows; "
                         "they are carried forward for staff clarification, not dropped.")
        for row in interpret:
            lines_by_id[row.source_id] = claimed.get(row.source_id) or RequestLine(
                evidence=row.text, source=f"file:{row.source_id}", quantity=row.quantity,
                description=row.description or row.text, separate_demand_confirmed=True)
    request = CustomerRequest(lines=tuple(lines_by_id[row.source_id] for row in rows),
                              untrusted_text="\n".join(row.text for row in rows))
    draft = calculate_draft(catalogue, policy, request)
    return draft, reconcile(rows, draft, notes), agent_result
