"""Local, employee-facing SpareQuote dashboard. Launch with streamlit run app.py."""
from datetime import datetime, timezone

import streamlit as st

from sparequote.dashboard import ROOT, SAMPLES, analyse, can_approve, fingerprint, revalidate, safe_trace

st.set_page_config(page_title="SpareQuote AI", page_icon="▦", layout="wide")
st.markdown("""<style>
.stApp {background:#f5f7fa;color:#172b3a}
.block-container {padding-top:2.5rem;max-width:1450px}
h1,h2,h3 {letter-spacing:-.025em}
[data-testid="stSidebar"] {background:#eaf0f4}
[data-testid="stMetric"] {background:white;border:1px solid #dce5eb;border-radius:12px;padding:16px}
[data-testid="stMetricLabel"] {color:#506575}
.stButton>button {border-radius:8px}
</style>""", unsafe_allow_html=True)  # Static styles only; never interpolate customer content.


def reset_review():
    for key in ("approval", "review_fingerprint", "source_reviewed", "commercial_reviewed", "instructions_acknowledged"):
        st.session_state.pop(key, None)


def reset_enquiry():
    reset_review()
    for key in ("result", "analysed_text"):
        st.session_state.pop(key, None)


def load_sample():
    choice = st.session_state.sample
    st.session_state.enquiry = (ROOT / "enquiries" / SAMPLES[choice]).read_text() if choice in SAMPLES else ""
    reset_enquiry()


def money(value):
    return f"£{value:,.2f}" if value is not None else "—"


with st.sidebar:
    st.title("SpareQuote AI")
    st.caption("TRADE OPERATIONS • DEMO")
    st.divider()
    st.selectbox("Sample enquiry", ["Paste your own", *SAMPLES], key="sample", on_change=load_sample)
    st.info("Fictional demonstration data only. Use synthetic enquiries; no real customer or company records.")
    st.caption("1. Capture the enquiry\n\n2. Verify catalogue matches\n\n3. Review and approve")
    st.divider()
    st.caption("GBP · Catalogue prices ex VAT\n\n20% illustrative VAT · Delivery excluded\n\nStock is a snapshot, never reserved.")

st.title("SpareQuote AI")
st.write("Turn unstructured trade enquiries into catalogue-verified quotation drafts for staff review.")
st.caption("FICTIONAL DEMONSTRATION DATA · Internal quotation assistant · No orders or customer communications")

left, right = st.columns([1.4, 1], gap="large")
with left:
    st.subheader("01 / Customer enquiry")
    text = st.text_area("Paste the customer’s request", key="enquiry", height=220, max_chars=20000,
                        placeholder="Please quote quantities and references, or describe the parts required…",
                        on_change=reset_enquiry)
    st.caption("The enquiry is treated as untrusted data. Analysis uses Gemini and may consume API quota.")
    clicked = st.button("Analyse enquiry", type="primary", disabled=not text.strip(), key="analyse")
    if clicked:
        reset_enquiry()
        with st.spinner("Checking requirements against the synthetic catalogue…"):
            try:
                st.session_state.result = analyse(text)
                st.session_state.analysed_text = text
            except Exception:
                st.session_state.result = {"status": "error", "error": "local_configuration", "trace": []}
                st.session_state.analysed_text = text
    # Also invalidate state if changed programmatically or restored from an old session.
    if st.session_state.get("analysed_text", text) != text:
        reset_enquiry()

result = st.session_state.get("result")
draft = None
if result and result.get("status") == "success":
    try:
        draft = revalidate(result, text)
        current_fingerprint = fingerprint(text, draft)
        if st.session_state.get("review_fingerprint") != current_fingerprint:
            reset_review()
            st.session_state.review_fingerprint = current_fingerprint
    except Exception:
        reset_review()
        st.error("The quotation could not be revalidated. Check the local catalogue and policy, then analyse again. Approval is blocked.")
elif result:
    code = (result.get("error") or "").split(":")[0]
    messages = {
        "missing_credentials": "Gemini credentials are missing. Configure GEMINI_API_KEY in the local .env file.",
        "rate_limit_or_quota": "Gemini quota or rate limit reached. No automatic retry was made.",
        "credentials_rejected": "Gemini rejected the credentials. Check the local configuration.",
        "credentials_or_permission_denied": "Gemini access was denied. Check the local configuration.",
        "local_configuration": "Check that the catalogue database exists and the demo policy is available.",
    }
    st.error(messages.get(code, "Analysis did not produce a verified draft. Review the enquiry and actual activity below, then explicitly retry if needed."))
    st.caption("No quotation approved. The deterministic manual-entry CLI remains available.")

with right:
    st.subheader("02 / Quotation overview")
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
        st.info("Paste an enquiry or choose a sample, then select Analyse enquiry.")
        st.caption("Catalogue checks and verified draft totals will appear here. Nothing is automatically approved.")

if draft:
    st.divider()
    st.subheader("03 / Verify requirements and matches")
    rows = []
    for i, line in enumerate(draft.lines, 1):
        product = line.match.product
        rows.append({"Line": i, "Requested reference": line.request.reference or "Not supplied",
                     "Matched reference": product.manufacturer_ref if product else "Unresolved",
                     "SKU": product.sku if product else "—", "Product": product.name if product else "Unresolved",
                     "Quantity": str(line.request.quantity) if line.request.quantity is not None else "Missing",
                     "Unit ex VAT": money(product.unit_price_ex_vat_gbp) if product else "—",
                     "Stock snapshot": str(product.stock_available) if product else "Unknown",
                     "Combined demand": str(line.stock.requested) if line.stock else "—",
                     "Ready line total": money(line.line_total_ex_vat), "Status": line.status.value})
    st.dataframe(rows, hide_index=True, width="stretch")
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

if result:
    with st.expander("Actual Gemini tool-call activity"):
        st.caption(f"Model: {result.get('model', 'Not called')} · API requests: {result.get('api_requests', 0)} · Started: {result.get('started_at', 'Not available')}")
        if result.get("trace"):
            st.json(safe_trace(result["trace"]), expanded=False)
        else:
            st.write("No tool calls were recorded for this attempt.")

if draft:
    st.divider()
    st.subheader("04 / Human review")
    st.caption("Review source completeness, quantities and catalogue compatibility. Correct unresolved information in the enquiry and analyse again.")
    source_ok = st.checkbox("I checked every requested item and quantity against the original enquiry.", key="source_reviewed")
    commercial_ok = st.checkbox("I reviewed compatibility, catalogue prices, stock limitations and demo commercial terms.", key="commercial_reviewed")
    acknowledged = False
    if draft.requires_instruction_acknowledgement:
        st.warning("Suspicious instructions were detected and ignored. Explicit staff acknowledgement is required.")
        acknowledged = st.checkbox("I acknowledge the suspicious instructions and have reviewed their impact.", key="instructions_acknowledged")
    eligible = can_approve(draft, source_ok, commercial_ok, acknowledged)
    if not eligible:
        st.session_state.pop("approval", None)
    if st.button("Approve reviewed draft", key="approve", type="primary", disabled=not eligible):
        st.session_state.approval = {"fingerprint": current_fingerprint, "at": datetime.now(timezone.utc).isoformat()}
    approval = st.session_state.get("approval")
    if approval and approval["fingerprint"] == current_fingerprint and eligible:
        st.success("Staff approved · fictional demonstration draft only")
        st.caption("Approval recorded for this browser session at " + approval["at"] + ". No communication, order, reservation or export was performed.")
    elif not draft.eligible_for_staff_approval:
        st.caption("Approval blocked until all line and commercial issues are resolved.")
    else:
        st.caption("Awaiting staff review and explicit approval. Any enquiry or quotation change resets approval.")
