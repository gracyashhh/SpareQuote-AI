"""Theme, progress-indicator and state-preservation tests (Phase 6).

Contrast expectations are the WCAG AA threshold (4.5:1) applied to the
palette pairs the interface actually renders. The Q13 totals come from
qa/expected_results.json (140.50 / 28.10 / 168.60).
"""
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from sparequote.catalogue import import_catalogue
from sparequote.quotation import calculate_draft
from sparequote.schemas import CustomerRequest, RequestLine
from sparequote.theme import PALETTES, contrast_ratio, css_for

ROOT = Path(__file__).resolve().parents[1]
Q13 = (ROOT / "enquiries/Q13_pdf_purchase_list.pdf").read_bytes()

CONTRAST_PAIRS = [("TEXT", "BG"), ("TEXT", "SURFACE"), ("MUTED", "BG"), ("MUTED", "SURFACE"),
                  ("MUTED", "SURFACE2"), ("LINK", "BG"), ("ACCENT", "BG"), ("ONPRIMARY", "PRIMARY"),
                  ("SUCCESS_TEXT", "SUCCESS_BG"), ("WARNING_TEXT", "WARNING_BG"),
                  ("ERROR_TEXT", "ERROR_BG"), ("INFO_TEXT", "INFO_BG")]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("pair", CONTRAST_PAIRS)
def test_palette_pairs_meet_wcag_aa(theme, pair):
    palette = PALETTES[theme]
    assert contrast_ratio(palette[pair[0]], palette[pair[1]]) >= 4.5


def test_css_blocks_are_complete_and_distinct():
    light, dark = css_for("light"), css_for("dark")
    assert light != dark
    for css in (light, dark):
        for selector in ("stFileUploader", "stBaseButton-primary", "stAlertContentError",
                         "stMetric", "stExpander", ".sq-step", ".sq-step.active"):
            assert selector in css
    assert css_for("sepia") == light  # unknown themes fall back safely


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
def ui(monkeypatch, catalogue, policy):
    # Prebuild the result in this thread: AppTest runs the app in another
    # thread, and the catalogue's SQLite connection is thread-bound.
    draft = calculate_draft(catalogue, policy, CustomerRequest(
        lines=[RequestLine(evidence="2 x AV-C35-A", source="text:0", reference="AV-C35-A", quantity=2)],
        untrusted_text="2 x AV-C35-A"))
    canned = {"status": "success", "draft": draft.model_dump(mode="json"), "trace": [], "api_requests": 0}
    monkeypatch.setattr("sparequote.dashboard.analyse", Mock(return_value=canned))
    agent = Mock(side_effect=AssertionError("deterministic imports must not call Gemini"))
    monkeypatch.setattr("sparequote.reconcile.run_agent", agent)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    return app


def style_text(app):
    return "\n".join(m.value for m in app.markdown if "<style>" in m.value)


def progress_text(app):
    return "\n".join(m.value for m in app.markdown if "sq-steps" in m.value)


def test_default_theme_is_light_and_switch_is_discoverable(ui):
    assert ui.radio(key="appearance").value == "Light"
    assert PALETTES["light"]["BG"] in style_text(ui)
    assert PALETTES["dark"]["BG"] not in style_text(ui)


def test_stage_transitions_end_at_review(ui):
    assert 'aria-label="Current stage: Import"' in progress_text(ui)
    ui.button(key="sample_stock").click().run()
    assert 'aria-label="Current stage: Analyse"' in progress_text(ui)
    ui.button(key="analyse").click().run()
    assert not ui.exception
    # Regression: after a successful analysis the stage is Review immediately,
    # in the same run, not one interaction later.
    assert 'aria-label="Current stage: Review"' in progress_text(ui)
    assert "Next step:" in progress_text(ui)


def test_theme_switch_preserves_upload_results_and_approval(ui):
    app = ui
    app.file_uploader(key="upload").set_value(("Q13_pdf_purchase_list.pdf", Q13, "application/pdf")).run()
    app.button(key="confirm_import").click().run()
    app.button(key="analyse").click().run()
    assert "£168.60" in [m.value for m in app.metric]
    app.checkbox(key="source_reviewed").check().run()
    app.checkbox(key="commercial_reviewed").check().run()
    app.button(key="approve").click().run()
    assert app.session_state.get("approval")

    app.radio(key="appearance").set_value("Dark").run()
    assert not app.exception
    assert PALETTES["dark"]["BG"] in style_text(app)
    assert app.session_state.get("approval")            # approval untouched
    assert "import" in app.session_state                # upload untouched
    assert "£168.60" in [m.value for m in app.metric]   # results untouched
    assert any(b.label == "Download approved quotation (CSV)" for b in app.download_button)

    app.radio(key="appearance").set_value("Light").run()
    assert app.session_state.get("approval")
    assert PALETTES["light"]["BG"] in style_text(app)
