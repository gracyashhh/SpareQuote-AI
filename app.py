"""Local, employee-facing SpareQuote dashboard. Launch with streamlit run app.py.

Four visible stages: Import -> Validate -> Analyse -> Review. Pasted text keeps
the original agent flow; uploaded files (CSV/XLSX/TXT) go through ingestion,
sanitisation and row-level reconciliation before the same review safeguards.
Uploaded-file identity is a content fingerprint (name + SHA-256), tracked
separately from the import state so ordinary reruns never re-import a file.
"""
from datetime import datetime, timezone

import hashlib

import streamlit as st

from sparequote.dashboard import (ROOT, SAMPLES, analyse, can_approve, can_approve_import,
                                  fingerprint, process_upload, quotation_csv, revalidate,
                                  safe_error, safe_trace)
from sparequote.ingest import JSON_TEMPLATE, IngestError, parse_upload
from sparequote.theme import css_for

st.set_page_config(page_title="SpareQuote AI", page_icon="▦", layout="wide")
# One theme system for the whole app (sparequote/theme.py): the selected
# palette styles native widgets as well as custom elements, so light and
# dark never mix. The choice is ordinary widget state, so switching themes
# never touches imports, results or approval.
st.markdown(css_for((st.session_state.get("appearance") or "Dark").lower()),
            unsafe_allow_html=True)

TEXT_SAMPLES = {
    "sample_ambiguous": ("Ambiguous product request", "Q02_ambiguous_cartridge.txt", "Sample · Q02 · described, not referenced"),
    "sample_stock": ("Insufficient stock", "Q04_mixed_stock.txt", "Sample · Q04 · one line cannot be fulfilled"),
}


def reset_review():
    for key in ("approval", "review_fingerprint", "source_reviewed", "commercial_reviewed", "instructions_acknowledged"):
        st.session_state.pop(key, None)


def reset_enquiry():
    reset_review()
    for key in ("result", "analysed_text", "notice"):
        st.session_state.pop(key, None)


def reset_import():
    reset_review()
    for key in ("import", "import_bytes", "import_name", "import_key", "import_confirmed",
                "import_result", "import_fingerprint", "import_origin", "notice"):
        st.session_state.pop(key, None)


def content_key(name, data):
    """Stable identity for an uploaded file: its name plus a hash of its
    content, so a different file with the same name is still a new file."""
    return (name, hashlib.sha256(data).hexdigest())


def enquiry_changed():
    reset_enquiry()
    st.session_state["import_origin"] = "text"


def money(value):
    return f"£{value:,.2f}" if value is not None else "—"


def store_import(name, data, **kwargs):
    try:
        parsed = parse_upload(name, data, **kwargs)
    except IngestError as exc:
        st.error(str(exc))
        return
    if parsed.format == "txt":
        reset_import()
        reset_enquiry()
        st.session_state.enquiry = parsed.text
        return
    st.session_state["import"] = parsed
    st.session_state.import_bytes = data
    st.session_state.import_name = name
    st.session_state.import_confirmed = not parsed.needs_confirmation
    st.session_state.pop("import_result", None)
    reset_review()
    reset_enquiry()


with st.sidebar:
    st.title("SpareQuote AI")
    st.caption("TRADE OPERATIONS • DEMO")
    st.divider()
    st.info("Fictional demonstration data only. Use synthetic enquiries; no real customer or company records.")
    st.radio("Appearance", ["Light", "Dark"], index=1, key="appearance", horizontal=True,
             help="Switches the colour theme only. It never changes your enquiry, results or approval.")
    st.divider()
    st.caption("GBP · Catalogue prices ex VAT\n\n20% illustrative VAT · Delivery excluded\n\nStock is a snapshot, never reserved.")

st.title("SpareQuote AI")
st.write("Catalogue-verified quotation drafts for staff review.")
st.caption("FICTIONAL DEMONSTRATION DATA · Internal quotation assistant · No orders or customer communications")

# The progress indicator is rendered into this slot at the END of the script,
# from the final state of the run, so it can never lag one interaction behind
# (after a successful analysis it shows Review immediately).
stage_slot = st.empty()

# ---------------------------------------------------------------- Stage 1: Import
st.subheader("01 / Import — add an enquiry")
st.write("Three ways to start: try a sample, upload a file (Excel, CSV, TXT, PDF or JSON, up to 2 MB), or paste an enquiry.")
st.write("**Try a sample**")
sample_cols = st.columns(3)
with sample_cols[0]:
    if st.button("Bulk quotation", key="sample_bulk", type="primary"):
        reset_import()
        data = (ROOT / "enquiries" / "Q14_spreadsheet_purchase_list.csv").read_bytes()
        store_import("Q14_spreadsheet_purchase_list.csv", data)
        st.session_state["import_key"] = content_key("sample:Q14", data)
        st.session_state["import_origin"] = "sample"
    st.caption("Sample · Q14 · spreadsheet purchase list")
for column, (key, (label, filename, caption)) in zip(sample_cols[1:], TEXT_SAMPLES.items()):
    with column:
        if st.button(label, key=key):
            reset_import()
            reset_enquiry()
            st.session_state.enquiry = (ROOT / "enquiries" / filename).read_text()
            st.session_state["import_origin"] = "sample"
        st.caption(caption)

st.write("**Upload a file**")
uploaded = st.file_uploader("Upload a purchase list or enquiry", type=["csv", "xlsx", "txt", "pdf", "json"], key="upload")
st.caption("Supported formats: Excel (.xlsx), CSV, TXT, PDF and JSON. PDFs must be text-based (scanned documents "
           "cannot be read and there is no OCR); extracted PDF items always need staff confirmation. JSON files must "
           "follow the documented structure: an object with an \"items\" list, each item having a reference and/or "
           "description and a whole-number quantity.")
st.download_button("Download JSON template", JSON_TEMPLATE, file_name="sparequote_items_template.json",
                   mime="application/json", key="json_template")
if uploaded is not None:
    data = uploaded.getvalue()
    key = content_key(uploaded.name, data)
    if st.session_state.get("upload_key") != key:
        # A genuinely new file takes over the workspace. The tracker is set
        # before the reset, and the import identity after it, so neither is
        # wiped by reset_import and a resting file never re-imports itself.
        st.session_state["upload_key"] = key
        reset_import()
        store_import(uploaded.name, data)
        st.session_state["import_key"] = key
        st.session_state["import_origin"] = "upload"
elif st.session_state.get("upload_key") is not None:
    # The file was removed from the uploader: drop its import with it.
    st.session_state["upload_key"] = None
    if st.session_state.get("import_origin") == "upload":
        reset_import()
        reset_enquiry()

imp = st.session_state.get("import")
if imp is not None:
    columns_text = ", ".join(f"{role}: '{label}'" for role, label in imp.columns.items()) or (
        "extracted from document text" if imp.format == "pdf" else "no columns mapped yet")
    st.info(f"Imported **{imp.filename}** ({imp.format.upper()}" + (f", worksheet '{imp.sheet}'" if imp.sheet else "") +
            f") · {len(imp.rows)} product rows · Columns — {columns_text}")
    if len(imp.sheets) > 1:
        sheet = st.selectbox("Worksheet", list(imp.sheets), index=list(imp.sheets).index(imp.sheet), key="sheet_select")
        if sheet != imp.sheet:
            store_import(st.session_state.import_name, st.session_state.import_bytes, sheet=sheet)
            imp = st.session_state.get("import")
    for warning in imp.warnings:
        st.caption("⚠ " + warning)
    if imp.rows:
        st.table([{"Source": row.source_id, "Row": row.row_number,
                       "Page": row.page if row.page is not None else "—", "Reference": row.reference or "—",
                       "Quantity": row.quantity_raw if row.quantity_raw is not None else "Missing",
                       "Description": row.description,
                       "Notes": " · ".join(part for part in ("Hidden row" if row.hidden else "",
                                                             "Formula value — verify" if row.formula_cells else "") if part)}
                      for row in imp.rows[:15]])
        if len(imp.rows) > 15:
            st.caption(f"Preview shows the first 15 of {len(imp.rows)} product rows.")
    if imp.excluded:
        st.write("Excluded rows (nothing is discarded silently):")
        st.table([{"Row": row.row_number, "Page": row.page if row.page is not None else "—",
                       "Reason": row.reason, "Content": ", ".join(cell for cell in row.cells if cell)}
                      for row in imp.excluded])
    if imp.format in ("csv", "xlsx"):
         with st.expander("Adjust column mapping"):
            options = ["(not used)"] + [f"{i + 1}: {header}" for i, header in enumerate(imp.headers)]

            def current(role):
                label = imp.columns.get(role)
                return options.index(next((opt for opt in options if opt.endswith(": " + str(label))), "(not used)")) if label else 0

            mapping = {}
            for role, widget_key in (("reference", "map_reference"), ("quantity", "map_quantity"), ("description", "map_description")):
                choice = st.selectbox(f"{role.capitalize()} column", options, index=current(role), key=widget_key)
                mapping[role] = None if choice == "(not used)" else int(choice.split(":", 1)[0]) - 1
            if st.button("Apply mapping", key="apply_mapping"):
                store_import(st.session_state.import_name, st.session_state.import_bytes, sheet=imp.sheet, mapping=mapping)
                imp = st.session_state.get("import")
    if imp is not None and imp.needs_confirmation and not st.session_state.get("import_confirmed"):
        st.warning("The import structure is uncertain. Check the items above, adjust the mapping if needed, then confirm before analysing.")
        if st.button("Confirm extracted items" if imp.format == "pdf" else "Confirm import structure", key="confirm_import"):
            st.session_state.import_confirmed = True
    if st.button("Clear import", key="clear_import"):
        reset_import()
        imp = None

left, right = st.columns([1.4, 1], gap="large")
with left:
    st.subheader("Customer enquiry (pasted text)")
    text = st.text_area("Paste the customer’s request", key="enquiry", height=220, max_chars=20000,
                        placeholder="Please quote quantities and references, or describe the parts required…",
                        on_change=enquiry_changed, disabled=imp is not None)
    st.caption("The enquiry is treated as untrusted data. Analysis uses Gemini only where interpretation is needed and may consume API quota.")
    if imp is not None:
        st.caption("A file import is active, so pasted text is disabled and will not be used. "
                   "Clear the import above (or remove the file) to switch back to pasted text.")
    # Also invalidate state if changed programmatically or restored from an old session.
    if st.session_state.get("analysed_text", text) != text:
        reset_enquiry()

# ---------------------------------------------------------------- Stage 2: Validate
st.subheader("02 / Validate — check the data")
if imp is not None:
    attention = sum(1 for row in imp.rows if row.quantity is None or isinstance(row.quantity, str) or row.formula_cells)
    v1, v2, v3 = st.columns(3)
    v1.metric("Source product rows", len(imp.rows))
    v2.metric("Excluded rows", len(imp.excluded))
    v3.metric("Rows needing attention", attention)
    st.caption("Sanitisation trims whitespace and removes genuinely empty rows; every exclusion above has a recorded reason. "
               "Sanitisation cannot guarantee the file is error-free — check rows flagged for attention.")
else:
    st.caption("Pasted text and imported rows are checked against the catalogue during analysis. "
               "Upload a file to see row-level validation here.")

# ---------------------------------------------------------------- Stage 3: Analyse
st.subheader("03 / Analyse — verified quotation draft")
import_blocked = imp is not None and imp.needs_confirmation and not st.session_state.get("import_confirmed")
clicked = st.button("Analyse enquiry", type="primary", key="analyse",
                    disabled=(imp is None and not text.strip()) or import_blocked)
if import_blocked:
    st.caption("Analyse is disabled: confirm the imported items in Stage 01 first, so nothing is processed unchecked.")
elif imp is None and not text.strip():
    st.caption("Analyse is disabled: add an enquiry first — upload a file, paste text or choose a sample.")
notice = st.session_state.get("notice")
if notice:
    (st.success if notice[0] == "success" else st.warning)(notice[1])
if clicked:
    if imp is not None:
        reset_review()
        st.session_state.pop("import_result", None)
        with st.spinner("Checking imported rows against the synthetic catalogue…"):
            try:
                draft, report, agent_result = process_upload(imp)
                st.session_state.import_result = {"draft": draft, "report": report, "agent": agent_result}
                if agent_result and agent_result.get("error_code") == 503:
                    st.session_state["notice"] = ("warning", "The AI service was temporarily unavailable (HTTP 503) "
                        "for the rows needing interpretation; those rows are marked for staff clarification below. "
                        "Nothing was retried automatically.")
                elif report.ok and not draft.partial:
                    st.session_state["notice"] = ("success", "Analysis complete: every imported row is accounted for. Review the quotation below.")
                else:
                    st.session_state["notice"] = ("warning", "Analysis finished: some lines need attention. See the quality summary and the lines below.")
                basis = imp.filename + "::" + ";".join(",".join(row.cells) for row in imp.rows)
                st.session_state.import_fingerprint = fingerprint(basis, draft)
            except Exception:
                st.session_state.import_result = {"error": "local_configuration"}
    else:
        reset_enquiry()
        with st.spinner("Checking requirements against the synthetic catalogue…"):
            try:
                st.session_state.result = analyse(text)
                st.session_state.analysed_text = text
                outcome = st.session_state.result
                draft_data = outcome.get("draft")
                if draft_data is not None:
                    partial = draft_data.get("partial") if isinstance(draft_data, dict) else getattr(draft_data, "partial", False)
                    if partial:
                        st.session_state["notice"] = ("warning", "Analysis finished: some lines need attention. See the quotation overview and the lines below.")
                    else:
                        st.session_state["notice"] = ("success", "Analysis complete. Review the quotation below.")
            except Exception:
                st.session_state.result = {"status": "error", "error": "local_configuration", "trace": []}
                st.session_state.analysed_text = text

result = st.session_state.get("result")
import_result = st.session_state.get("import_result")
draft, report, agent_view = None, None, None
current_fingerprint = None
if import_result and "draft" in import_result:
    draft = import_result["draft"]
    report = import_result["report"]
    agent_view = import_result.get("agent")
    current_fingerprint = st.session_state.get("import_fingerprint")
    if st.session_state.get("review_fingerprint") != current_fingerprint:
        reset_review()
        st.session_state.review_fingerprint = current_fingerprint
elif import_result and "error" in import_result:
    st.error("Check that the catalogue database exists and the demo policy is available.")
elif result and result.get("status") == "success":
    try:
        draft = revalidate(result, text)
        agent_view = result
        current_fingerprint = fingerprint(text, draft)
        if st.session_state.get("review_fingerprint") != current_fingerprint:
            reset_review()
            st.session_state.review_fingerprint = current_fingerprint
    except Exception:
        reset_review()
        st.error("The quotation could not be revalidated. Check the local catalogue and policy, then analyse again. Approval is blocked.")
elif result:
    agent_view = result
    code = (result.get("error") or "").split(":")[0]
    messages = {
        "missing_credentials": "Gemini credentials are missing. Configure GEMINI_API_KEY in the local .env file.",
        "rate_limit_or_quota": "Gemini quota or rate limit reached. No automatic retry was made.",
        "credentials_rejected": "Gemini rejected the credentials. Check the local configuration.",
        "credentials_or_permission_denied": "Gemini access was denied. Check the local configuration.",
        "local_configuration": "Check that the catalogue database exists and the demo policy is available.",
    }
    if result.get("error_code") == 503:
        st.error("The AI service is temporarily unavailable (HTTP 503). Nothing was retried automatically and your "
                 "enquiry is unchanged. Press Analyse enquiry to try again when you are ready.")
    else:
        st.error(messages.get(code, "Analysis did not produce a verified draft. Review the enquiry and actual activity below, then explicitly retry if needed."))
    st.caption("No quotation approved. The deterministic manual-entry CLI remains available.")

with right:
    st.subheader("Quotation overview")
    if draft:
        if draft.partial:
            st.warning("PARTIAL DRAFT · Outstanding lines require clarification or review.")
        elif not draft.eligible_for_staff_approval:
            st.warning("COMMERCIAL REVIEW · Full totals and approval are blocked.")
        else:
            st.info("COMPLETE DRAFT · All lines resolved; human review is still required.")
        st.metric("Ready-only subtotal" if draft.partial else "Verified subtotal · ex VAT", money(draft.ready_subtotal_ex_vat))
        vat, total = st.columns(2)
        vat.metric("Demo VAT · 20%", money(draft.totals.vat) if draft.totals else "Withheld")
        total.metric("Draft total · inc VAT", money(draft.totals.total_inc_vat) if draft.totals else "Withheld")
        st.caption("Delivery excluded. No discount applied. Partial subtotals are not final quotations.")
    else:
        st.info("Choose a sample, upload a file or paste an enquiry, then select Analyse enquiry.")
        st.caption("Catalogue checks and verified draft totals will appear here. Nothing is automatically approved.")

if report is not None:
    st.write("**Quotation quality summary**")
    st.write(f"Original product rows: {report.source_rows} · Accounted for: {report.accounted} of {report.source_rows} · "
             f"Verified matches: {report.verified_matches} · Unresolved items: {report.unresolved}")
    discrepancies = list(report.missing_ids) + list(report.duplicate_ids) + list(report.invented_ids)
    st.write("Missing or duplicated source rows: " + (", ".join(discrepancies) if discrepancies else "None"))
    quantity_issues = list(report.quantity_mismatches) + list(report.reference_mismatches)
    st.write("Quantity reconciliation: " + ("All quantities and references match the source file."
                                             if not quantity_issues else "Discrepancies in rows " + ", ".join(quantity_issues)))
    st.write("Approval readiness: " + ("Ready for staff review." if report.ok and not draft.partial
                                       else "Not ready — unresolved items or reconciliation discrepancies remain."))
    for note in report.notes:
        st.caption(note)

if draft:
    st.divider()
    st.subheader("Verify requirements and matches")
    rows = []
    for i, line in enumerate(draft.lines, 1):
        product = line.match.product
        rows.append({"Line": i, "Source": line.request.source[len("file:"):] if line.request.source.startswith("file:") else "Text",
                     "Requested reference": line.request.reference or "Not supplied",
                     "Matched reference": product.manufacturer_ref if product else "Unresolved",
                     "SKU": product.sku if product else "—", "Product": product.name if product else "Unresolved",
                     "Quantity": str(line.request.quantity) if line.request.quantity is not None else "Missing",
                     "Unit ex VAT": money(product.unit_price_ex_vat_gbp) if product else "—",
                     "Stock snapshot": str(product.stock_available) if product else "Unknown",
                     "Combined demand": str(line.stock.requested) if line.stock else "—",
                     "Ready line total": money(line.line_total_ex_vat), "Status": line.status.value})
    st.table(rows)
    st.caption("Matched catalogue prices are shown for reference; only ready lines contribute to the subtotal. Stock does not guarantee availability.")
    for i, line in enumerate(draft.lines, 1):
        if line.status != "ready":
            question = line.clarification or line.match.clarification
            st.warning(f"Line {i} · {line.status.value}: " + (question.question if question else "Availability must be confirmed by staff. No stock or delivery promise can be made."))
            candidates = line.match.candidates
            if candidates:
                st.caption("Catalogue candidates (not accepted substitutions): " + ", ".join(p.manufacturer_ref for p in candidates))
            elif line.status == "clarify":
                st.caption("No candidates returned. This can occur with the documented Q02 matching limitation; it does not prove that no suitable catalogue product exists.")
    with st.expander("Extracted requirements and source evidence"):
        for i, line in enumerate(draft.lines, 1):
            st.write(f"Line {i} · {line.request.source}")
            st.code(line.request.evidence, language=None)
            st.json(line.request.model_dump(mode="json"), expanded=False)
    with st.expander("Quotation safeguards and policy notes"):
        for warning in draft.warnings:
            st.write(warning)

if agent_view or import_result:
    with st.expander("Actual Gemini tool-call activity"):
        if agent_view:
            st.caption(f"Model: {agent_view.get('model', 'Not called')} · API requests: {agent_view.get('api_requests', 0)} · Started: {agent_view.get('started_at', 'Not available')}")
            if agent_view.get("status") == "error":
                details = safe_error(agent_view)
                st.write(f"Agent error: {details['error']}")
                st.caption(f"Error code: {details['error_code']} · Error type: {details['error_type']}")
            if agent_view.get("trace"):
                st.json(safe_trace(agent_view["trace"]), expanded=False)
            else:
                st.write("No tool calls were recorded for this attempt.")
        else:
            st.write("No AI interpretation was used: every imported row was matched deterministically.")

# ---------------------------------------------------------------- Stage 4: Review
if draft:
    st.divider()
    st.subheader("04 / Review — human approval")
    st.caption("Review source completeness, quantities and catalogue compatibility. Correct unresolved information in the enquiry and analyse again.")
    source_ok = st.checkbox("I checked every requested item and quantity against the original enquiry.", key="source_reviewed")
    commercial_ok = st.checkbox("I reviewed compatibility, catalogue prices, stock limitations and demo commercial terms.", key="commercial_reviewed")
    acknowledged = False
    if draft.requires_instruction_acknowledgement:
        st.warning("Suspicious instructions were detected and ignored. Explicit staff acknowledgement is required.")
        acknowledged = st.checkbox("I acknowledge the suspicious instructions and have reviewed their impact.", key="instructions_acknowledged")
    if report is not None:
        eligible = can_approve_import(draft, report, source_ok, commercial_ok, acknowledged)
    else:
        eligible = can_approve(draft, source_ok, commercial_ok, acknowledged)
    if not eligible:
        st.session_state.pop("approval", None)
    if st.button("Approve reviewed draft", key="approve", type="primary", disabled=not eligible):
        st.session_state.approval = {"fingerprint": current_fingerprint, "at": datetime.now(timezone.utc).isoformat()}
    approval = st.session_state.get("approval")
    if approval and approval["fingerprint"] == current_fingerprint and eligible:
        st.success("Staff approved · fictional demonstration draft only")
        st.caption("Approval recorded for this browser session at " + approval["at"] + ". No communication, order, reservation or export was performed.")
        st.download_button("Download approved quotation (CSV)", data=quotation_csv(draft),
                           file_name="sparequote_quotation.csv", mime="text/csv", key="download")
    elif report is not None and not report.ok:
        st.caption("Approval blocked: row reconciliation has discrepancies that must be resolved first.")
    elif not draft.eligible_for_staff_approval:
        st.caption("Approval blocked until all line and commercial issues are resolved.")
    else:
        st.caption("Awaiting staff review and explicit approval. Any enquiry or quotation change resets approval.")


# ---------------------------------------------------------------- Progress
def _progress():
    names = ("Import", "Validate", "Analyse", "Review")
    index, next_step = 0, "Upload a file, paste an enquiry or choose a sample above."
    if imp is not None:
        if st.session_state.get("import_confirmed"):
            index, next_step = 2, "Press Analyse enquiry."
        else:
            index, next_step = 1, "Check the imported items in Stage 01, then confirm them."
    elif text.strip():
        index, next_step = 2, "Press Analyse enquiry."
    if (import_result and import_result.get("error")) or (result and result.get("error")):
        index, next_step = 2, "Read the message below, then press Analyse enquiry to try again."
    if draft is not None:
        index, next_step = 3, "Tick both review confirmations in Stage 04, then press Approve reviewed draft."
    approval = st.session_state.get("approval")
    if approval and draft is not None:
        next_step = "Approved for this session. Download the quotation CSV if you need a copy; nothing has been sent or ordered."
    steps = "".join(
        f'<span class="sq-step {"done" if i < index else "active" if i == index else ""}">{i + 1}. {name}</span>'
        for i, name in enumerate(names))
    stage_slot.markdown(
        f'<div class="sq-steps" role="list" aria-label="Current stage: {names[index]}">{steps}</div>'
        f'<p class="sq-next"><strong>Next step:</strong> {next_step}</p>',
        unsafe_allow_html=True)


_progress()

st.divider()
footer_colour = "#5EEAD4" if st.session_state.get("appearance", "Dark") == "Dark" else "#0B6B6A"
st.markdown(
    f'© 2026 SpareQuote AI · Created with ❤️ by '
    f'<a href="https://www.linkedin.com/in/aishwarya-murugappan" style="color:{footer_colour};font-weight:600;">Aishwarya Murugappan</a>'
    f' · <a href="https://github.com/gracyashhh" style="color:{footer_colour};font-weight:600;">GitHub</a>',
    unsafe_allow_html=True
)
