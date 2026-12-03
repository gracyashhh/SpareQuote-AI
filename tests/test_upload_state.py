"""Regression tests for real uploaded-file state management (Phase 5).

These drive the actual file_uploader widget rather than sample buttons:
the Phase 4 defect was that import_key was assigned immediately before
reset_import() removed it, so every rerun re-imported the file and wiped
confirmation, results and approval. Expectations (notably the Q13 totals
140.50 / 28.10 / 168.60) come from qa/expected_results.json.
"""
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from sparequote.catalogue import import_catalogue

ROOT = Path(__file__).resolve().parents[1]
Q13 = (ROOT / "enquiries/Q13_pdf_purchase_list.pdf").read_bytes()
Q14 = (ROOT / "enquiries/Q14_spreadsheet_purchase_list.csv").read_bytes()


@pytest.fixture(scope="module", autouse=True)
def app_catalogue_db():
    db = ROOT / "catalogue.sqlite3"
    if db.exists():
        yield
        return
    import_catalogue(ROOT / "data/catalogue.csv", db)
    yield
    db.unlink(missing_ok=True)


@pytest.fixture
def ui(monkeypatch):
    agent = Mock(side_effect=AssertionError("Q13/Q14 imports must not call Gemini"))
    monkeypatch.setattr("sparequote.reconcile.run_agent", agent)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    return app


def upload(app, name, data, mime="application/pdf"):
    app.file_uploader(key="upload").set_value((name, data, mime)).run()
    assert not app.exception


def approve(app):
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    assert not app.button(key="approve").disabled
    app.button(key="approve").click().run()
    assert any("Staff approved" in s.value for s in app.success)


def test_q13_pdf_full_workflow_without_gemini(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    imp = app.session_state["import"]
    assert imp.format == "pdf" and len(imp.rows) == 3 and len(imp.excluded) == 5
    confirm = app.button(key="confirm_import")
    assert confirm.label == "Confirm extracted items"
    assert app.button(key="analyse").disabled  # blocked until confirmation
    confirm.click().run()
    assert app.session_state["import_confirmed"] is True
    app.run()
    app.run()  # ordinary reruns must not reset confirmation (the Phase 4 bug)
    assert app.session_state["import_confirmed"] is True
    assert not app.button(key="analyse").disabled
    app.button(key="analyse").click().run()
    assert not app.exception
    values = [m.value for m in app.metric]
    assert "£140.50" in values and "£28.10" in values and "£168.60" in values
    app.run()  # results persist across reruns
    assert "£168.60" in [m.value for m in app.metric]
    approve(app)
    assert any(b.label == "Download approved quotation (CSV)" for b in app.download_button)
    app.run()  # approval persists across ordinary reruns
    assert app.session_state.get("approval")
    assert any(b.label == "Download approved quotation (CSV)" for b in app.download_button)


def test_replacing_upload_resets_confirmation_results_and_approval(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    app.button(key="confirm_import").click().run()
    app.button(key="analyse").click().run()
    approve(app)
    upload(app, "Q14_spreadsheet_purchase_list.csv", Q14, "text/csv")
    imp = app.session_state["import"]
    assert imp.format == "csv" and len(imp.rows) == 3
    assert "import_result" not in app.session_state
    assert "approval" not in app.session_state
    assert "£168.60" not in [m.value for m in app.metric]


def test_same_name_different_content_is_a_new_file(ui):
    app = ui
    upload(app, "list.csv", b"Reference,Quantity\nAV-C35-A,2\n", "text/csv")
    assert [row.reference for row in app.session_state["import"].rows] == ["AV-C35-A"]
    upload(app, "list.csv", b"Reference,Quantity\nNW-R23-T,5\nCL-F2-D,1\n", "text/csv")
    assert [row.reference for row in app.session_state["import"].rows] == ["NW-R23-T", "CL-F2-D"]


def test_clearing_the_upload_clears_its_import(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    assert "import" in app.session_state
    app.file_uploader(key="upload").clear().run()
    assert "import" not in app.session_state
    assert app.button(key="analyse").disabled


def test_resting_upload_does_not_override_a_sample(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    app.button(key="sample_stock").click().run()
    assert "import" not in app.session_state
    assert "NW-R25-T" in app.text_area(key="enquiry").value
    app.run()
    app.run()  # the file still sitting in the uploader must not come back
    assert "import" not in app.session_state
    assert "NW-R25-T" in app.text_area(key="enquiry").value


def test_switching_modes_invalidates_approval(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    app.button(key="confirm_import").click().run()
    app.button(key="analyse").click().run()
    approve(app)
    app.button(key="sample_ambiguous").click().run()
    assert "approval" not in app.session_state
    assert "import" not in app.session_state


def test_text_area_disabled_while_file_import_active(ui):
    app = ui
    upload(app, "Q13_pdf_purchase_list.pdf", Q13)
    assert app.text_area(key="enquiry").disabled
    app.button(key="clear_import").click().run()
    assert not app.text_area(key="enquiry").disabled


def test_http_503_message_offers_explicit_retry(ui, monkeypatch):
    fake = Mock(return_value={"status": "error", "error": "api_or_network_failure",
                              "error_code": 503, "error_type": "ServerError", "trace": [], "api_requests": 1})
    monkeypatch.setattr("sparequote.dashboard.analyse", fake)
    app = ui
    app.text_area(key="enquiry").set_value("2 x AV-C35-A").run()
    app.button(key="analyse").click().run()
    assert not app.exception
    errors = [e.value for e in app.error]
    assert any("temporarily unavailable" in e and "503" in e for e in errors)
    assert any("Press Analyse enquiry to try again" in e for e in errors)
    assert fake.call_count == 1  # no automatic retry
