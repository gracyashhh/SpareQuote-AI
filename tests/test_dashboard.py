"""Streamlit interaction tests: mock only the paid agent boundary."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from sparequote.catalogue import import_catalogue
from sparequote.dashboard import safe_error
from sparequote.quotation import calculate_draft
from sparequote.schemas import CustomerRequest, RequestLine

ROOT = Path(__file__).resolve().parents[1]


def result(catalogue, policy, text="2 x AV-C35-A", reference="AV-C35-A", quantity=2, **request_fields):
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=[RequestLine(
        evidence=text, source="text:0", reference=reference, quantity=quantity)], untrusted_text=text, **request_fields))
    # This is test data, never a UI runtime fallback or purported live trace.
    return {"status": "success", "draft": draft.model_dump(mode="json"), "trace": [], "api_requests": 0}


@pytest.fixture(scope="module", autouse=True)
def app_catalogue_db():
    """app.py revalidates against ROOT/catalogue.sqlite3, which is a generated,
    gitignored file. Create it only when absent so the suite is self-contained
    on a fresh checkout; never overwrite or delete an existing application database."""
    db = ROOT / "catalogue.sqlite3"
    if db.exists():
        yield
        return
    import_catalogue(ROOT / "data/catalogue.csv", db)
    yield
    db.unlink(missing_ok=True)


@pytest.fixture
def ui(monkeypatch, catalogue, policy):
    fake = Mock(return_value=result(catalogue, policy))
    monkeypatch.setattr("sparequote.dashboard.analyse", fake)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=10).run()
    return app, fake


def analyse(app, text="2 x AV-C35-A"):
    app.text_area(key="enquiry").set_value(text).run()
    app.button(key="analyse").click().run()
    assert not app.exception


def approve(app):
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    app.button(key="approve").click().run()


def test_initial_and_sample_selection_no_api(ui):
    app, fake = ui
    assert not app.exception
    assert app.title[1].value == "SpareQuote AI" or app.title[0].value == "SpareQuote AI"
    assert app.button(key="analyse").disabled
    app.button(key="sample_stock").click().run()
    assert "NW-R25-T" in app.text_area(key="enquiry").value
    fake.assert_not_called()


def test_analysis_reruns_and_approval(ui):
    app, fake = ui
    analyse(app)
    assert [x.value for x in app.metric] == ["£25.00", "£5.00", "£30.00"]
    assert app.button(key="approve").disabled
    approve(app)
    assert app.session_state["approval"]
    assert any("Staff approved" in s.value for s in app.success)
    app.run()
    assert fake.call_count == 1
    app.checkbox(key="source_reviewed").uncheck().run()
    assert "approval" not in app.session_state


def test_text_and_sample_changes_reset_results(ui):
    app, fake = ui
    analyse(app)
    approve(app)
    app.text_area(key="enquiry").set_value("3 x AV-C35-A").run()
    assert "approval" not in app.session_state and "result" not in app.session_state
    assert len(app.metric) == 0
    app.button(key="sample_ambiguous").click().run()
    assert "result" not in app.session_state
    assert fake.call_count == 1


def test_repeat_analysis_resets_review(ui):
    app, fake = ui
    analyse(app)
    approve(app)
    app.button(key="analyse").click().run()
    assert "approval" not in app.session_state
    assert not app.checkbox(key="source_reviewed").value
    assert fake.call_count == 2


@pytest.mark.parametrize("reference,quantity,fields", [
    ("NW-R25-B", 6, {}), ("CL-F2-OLD", 2, {}), ("UNKNOWN", 2, {}),
    ("AV-C35-A", -1, {}), ("AV-C35-A", 2, {"discount_requested": True}),
])
def test_unresolved_and_commercial_review_block_approval(ui, catalogue, policy, reference, quantity, fields):
    app, fake = ui
    fake.return_value = result(catalogue, policy, reference=reference, quantity=quantity, **fields)
    analyse(app)
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    assert app.button(key="approve").disabled
    assert app.metric[1].value == "Withheld"


def test_instruction_acknowledgement_required(ui, catalogue, policy):
    app, fake = ui
    fake.return_value = result(catalogue, policy, suspicious_instructions=True)
    analyse(app)
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    assert app.button(key="approve").disabled
    app.checkbox(key="instructions_acknowledged").check().run()
    assert not app.button(key="approve").disabled


def test_changed_quotation_resets_approval(ui):
    app, fake = ui
    analyse(app)
    approve(app)
    changed = deepcopy(app.session_state["result"])
    changed["draft"]["lines"][0]["request"]["quantity"] = 3
    app.session_state["result"] = changed
    app.run()
    assert "approval" not in app.session_state
    assert not app.checkbox(key="source_reviewed").value
    assert app.metric[0].value == "£37.50"
    assert fake.call_count == 1


def test_failure_no_stale_draft_or_retry(ui):
    app, fake = ui
    analyse(app)
    approve(app)
    fake.return_value = {"status": "error", "error": "rate_limit_or_quota", "trace": []}
    app.button(key="analyse").click().run()
    assert "approval" not in app.session_state
    assert len(app.metric) == 0 and app.error
    app.run()
    assert fake.call_count == 2


def test_unexpected_error_is_not_exposed(ui):
    app, fake = ui
    fake.side_effect = RuntimeError("SECRET-DO-NOT-DISPLAY")
    analyse(app)
    assert app.error
    assert "SECRET-DO-NOT-DISPLAY" not in str(app)


def test_trace_credential_redaction(monkeypatch):
    from sparequote.dashboard import safe_trace
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    assert safe_trace([{"outcome": "secret-value"}]) == [{"outcome": "[REDACTED]"}]


def test_partial_quote_only_counts_ready_lines(ui, catalogue, policy):
    app, fake = ui
    text = "Quote 5 x NW-R25-T and 6 x NW-R25-B"
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=[
        RequestLine(source="text", evidence=text, reference="NW-R25-T", quantity=5),
        RequestLine(source="text", evidence=text, reference="NW-R25-B", quantity=6)], untrusted_text=text))
    fake.return_value = {"status": "success", "draft": draft.model_dump(mode="json"), "trace": []}
    analyse(app, text)
    assert [x.value for x in app.metric] == ["£42.50", "Withheld", "Withheld"]
    assert app.button(key="approve").disabled
    assert any("PARTIAL DRAFT" in x.value for x in app.warning)


def test_q02_no_candidates_is_explicit(ui, catalogue, policy):
    app, fake = ui
    text = "10 x 35 mm ceramic mixer cartridges"
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=[RequestLine(
        source="text", evidence=text, quantity=10, category="tap_cartridge", description="cartridges",
        specifications={"diameter": "35 mm"})], untrusted_text=text))
    fake.return_value = {"status": "success", "draft": draft.model_dump(mode="json"), "trace": []}
    analyse(app, text)
    assert any("documented Q02" in x.value for x in app.caption)
    assert app.button(key="approve").disabled


def rendered_text(app):
    elements = list(app.markdown) + list(app.caption) + list(app.error) + list(app.json)
    return [str(x.value) for x in elements]


def test_agent_error_details_are_displayed(ui):
    app, fake = ui
    fake.return_value = {"status": "error", "model": "gemini-3.5-flash-lite", "api_requests": 1,
                         "trace": [], "started_at": "2026-12-03T00:00:00+00:00",
                         "error": "invalid_response_or_tool_limit: no function calls returned; finish_reason=STOP",
                         "error_code": None, "error_type": None}
    analyse(app)
    texts = rendered_text(app)
    assert any("invalid_response_or_tool_limit" in t and "finish_reason=STOP" in t for t in texts)
    assert any("No tool calls were recorded" in t for t in texts)


def test_agent_error_display_preserves_credential_confidentiality(ui, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "TEST-SECRET-KEY-123")
    app, fake = ui
    fake.return_value = {"status": "error", "model": "gemini-3.5-flash-lite", "api_requests": 1,
                         "trace": [], "started_at": "2026-12-03T00:00:00+00:00",
                         "error": "api_or_network_failure while using TEST-SECRET-KEY-123",
                         "error_code": None, "error_type": "APIError"}
    analyse(app)
    texts = rendered_text(app)
    assert all("TEST-SECRET-KEY-123" not in t for t in texts)
    assert any("[REDACTED]" in t for t in texts)


def test_safe_error_redacts_credential(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "TEST-SECRET-KEY-123")
    details = safe_error({"error": "failure TEST-SECRET-KEY-123", "error_code": 500, "error_type": "APIError"})
    assert "TEST-SECRET-KEY-123" not in details["error"]
    assert "[REDACTED]" in details["error"]
    assert details["error_code"] == 500
    assert details["error_type"] == "APIError"


def test_bulk_sample_import_analyse_approve_download(ui):
    app, fake = ui
    app.button(key="sample_bulk").click().run()
    assert not app.exception
    assert len(app.session_state["import"].rows) == 3
    assert not app.button(key="analyse").disabled
    app.button(key="analyse").click().run()
    assert not app.exception
    values = [x.value for x in app.metric]
    assert "£217.80" in values and "£43.56" in values and "£261.36" in values
    assert any("Accounted for: 3 of 3" in t for t in rendered_text(app))
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    assert not app.button(key="approve").disabled
    app.button(key="approve").click().run()
    assert any("Staff approved" in s.value for s in app.success)
    assert any(button.label == "Download approved quotation (CSV)" for button in app.download_button)
    fake.assert_not_called()  # referenced rows never reach the paid agent boundary


def test_switching_from_import_to_text_sample_resets_approval(ui):
    app, fake = ui
    app.button(key="sample_bulk").click().run()
    app.button(key="analyse").click().run()
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    app.button(key="approve").click().run()
    assert app.session_state.get("approval")
    app.button(key="sample_stock").click().run()
    assert "approval" not in app.session_state
    assert "import" not in app.session_state
    assert "NW-R25-T" in app.text_area(key="enquiry").value
