"""Single source of truth for the dashboard's visual themes.

The previous static stylesheet hardcoded a light page background while
Streamlit's native widgets followed the viewer's own theme, producing
unreadable mixtures. Here both themes are complete, self-contained
stylesheets generated from one template and one palette each, so every
widget the app uses is coloured consistently in the selected mode.

Palettes target WCAG AA: body text, muted text, links, primary-button text
and alert text all reach at least 4.5:1 against their backgrounds (verified
by tests/test_theme.py). No business logic lives in this module.
"""
from string import Template

PALETTES = {
    "light": {
        "BG": "#F4F7FA", "SURFACE": "#FFFFFF", "SURFACE2": "#EAF0F5",
        "TEXT": "#132433", "MUTED": "#43586B", "BORDER": "#C3D2DE",
        "PRIMARY": "#10314F", "ONPRIMARY": "#FFFFFF",
        "TEAL": "#0B6B6A", "ACCENT": "#0B6B6A", "LINK": "#0B5FA5",
        "SUCCESS_BG": "#E3F2E8", "SUCCESS_TEXT": "#14532D",
        "WARNING_BG": "#FFF3D1", "WARNING_TEXT": "#5C4300",
        "ERROR_BG": "#FBEAEA", "ERROR_TEXT": "#7A1F1F",
        "INFO_BG": "#E6EEF7", "INFO_TEXT": "#173F5F",
    },
    "dark": {
        "BG": "#0C1622", "SURFACE": "#14222F", "SURFACE2": "#1B2C3D",
        "TEXT": "#E9F0F5", "MUTED": "#A7BAC9", "BORDER": "#2C4256",
        "PRIMARY": "#0B6B6A", "ONPRIMARY": "#FFFFFF",
        "TEAL": "#0E7C7B", "ACCENT": "#6FC3C2", "LINK": "#6FC3C2",
        "SUCCESS_BG": "#123527", "SUCCESS_TEXT": "#9AD9B4",
        "WARNING_BG": "#3A2F10", "WARNING_TEXT": "#F5D67A",
        "ERROR_BG": "#3D1A1A", "ERROR_TEXT": "#F3B4B4",
        "INFO_BG": "#16324A", "INFO_TEXT": "#A9CBE8",
    },
}

_TEMPLATE = Template("""
.stApp {background:$BG;color:$TEXT}
.block-container {padding-top:1.3rem;max-width:1400px}
h1,h2,h3,h4 {color:$TEXT;letter-spacing:-.02em}
[data-testid="stSidebar"] {background:$SURFACE2;color:$TEXT}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {color:$MUTED}
.stMarkdown, .stMarkdown p, [data-testid="stWidgetLabel"] p, [data-testid="stCheckbox"] label p {color:$TEXT}
a, a:visited {color:$LINK}
[data-testid="stMetric"] {background:$SURFACE;border:1px solid $BORDER;border-radius:12px;padding:14px 16px}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {color:$MUTED}
[data-testid="stMetricValue"] {color:$TEXT}
.stButton>button, .stDownloadButton>button {background:$SURFACE;color:$TEXT;border:1px solid $BORDER;border-radius:8px;font-weight:500}
.stButton>button:hover, .stDownloadButton>button:hover {border-color:$TEAL}
[data-testid="stBaseButton-primary"] {background:$PRIMARY !important;color:$ONPRIMARY !important;border-color:$PRIMARY !important}
.stButton>button:disabled, .stDownloadButton>button:disabled {background:$SURFACE2 !important;color:$MUTED !important;border-color:$BORDER !important;opacity:1}
[data-testid="stFileUploader"] section {background:$SURFACE;border:1.5px dashed $BORDER;color:$TEXT;border-radius:10px}
[data-testid="stFileUploader"] section button {background:$SURFACE2;color:$TEXT;border:1px solid $BORDER;border-radius:6px}
[data-testid="stTextArea"] textarea, [data-testid="stTextInput"] input {background:$SURFACE;color:$TEXT;border:1px solid $BORDER;border-radius:8px}
[data-testid="stTextArea"] textarea:disabled {background:$SURFACE2;color:$MUTED}
[data-testid="stSelectbox"] [data-baseweb="select"]>div {background:$SURFACE;color:$TEXT;border-color:$BORDER}
[data-testid="stRadio"] label p {color:$TEXT}
[data-testid="stExpander"] {background:$SURFACE;border:1px solid $BORDER;border-radius:10px}
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary p {color:$TEXT}
[data-testid="stAlert"] {border-radius:10px;border:1px solid $BORDER}
[data-testid="stHeader"] {background:$BG}
[data-testid="stToolbar"], [data-testid="stMainMenuButton"], [data-testid="stAppDeployButton"] button {color:$TEXT}
[data-testid="stAlertContentSuccess"] {background:$SUCCESS_BG;color:$SUCCESS_TEXT}
[data-testid="stAlertContentWarning"] {background:$WARNING_BG;color:$WARNING_TEXT}
[data-testid="stAlertContentError"] {background:$ERROR_BG;color:$ERROR_TEXT}
[data-testid="stAlertContentInfo"] {background:$INFO_BG;color:$INFO_TEXT}
[data-testid^="stAlertContent"] p {color:inherit}
[data-testid="stAlertContainer"]:has(> [data-testid="stAlertContentSuccess"]) {background:$SUCCESS_BG}
[data-testid="stAlertContainer"]:has(> [data-testid="stAlertContentWarning"]) {background:$WARNING_BG}
[data-testid="stAlertContainer"]:has(> [data-testid="stAlertContentError"]) {background:$ERROR_BG}
[data-testid="stAlertContainer"]:has(> [data-testid="stAlertContentInfo"]) {background:$INFO_BG}
[data-testid="stTable"] table {background:$SURFACE;color:$TEXT;border:1px solid $BORDER;border-radius:10px}
[data-testid="stTable"] th {background:$SURFACE2;color:$TEXT;border-color:$BORDER}
[data-testid="stTable"] td {border-color:$BORDER;color:$TEXT}
[data-testid="stJson"] {background:$SURFACE2;border-radius:8px}
.sq-steps {display:flex;gap:.5rem;flex-wrap:wrap;margin:.1rem 0 .35rem}
.sq-step {padding:.35rem .85rem;border-radius:999px;background:$SURFACE2;color:$MUTED;border:1px solid $BORDER;font-size:.85rem}
.sq-step.done {background:$TEAL;color:#FFFFFF;border-color:$TEAL}
.sq-step.active {background:$PRIMARY;color:$ONPRIMARY;border-color:$PRIMARY;font-weight:700}
.sq-next {color:$TEXT;font-size:.95rem;margin:0 0 .5rem}
.sq-next strong {color:$ACCENT}
""")


def css_for(theme):
    """Return the <style> block for 'light' or 'dark' (unknown -> light)."""
    palette = PALETTES.get(theme, PALETTES["light"])
    return "<style>" + _TEMPLATE.substitute(palette) + "</style>"


def contrast_ratio(foreground, background):
    """WCAG relative-luminance contrast ratio between two #RRGGBB colours."""
    def luminance(hex_colour):
        channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)
