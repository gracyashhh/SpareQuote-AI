# SpareQuote AI — internal trade quotation dashboard

Phase 2B adds a local Streamlit operations dashboard over the existing Gemini agent and deterministic backend. Supplied data and QA labels are unchanged. All data is fictional demonstration data.

## Launch the dashboard

From the project directory:

```sh
.venv/bin/python -m pip install -r requirements-lock.txt
# First setup only, if catalogue.sqlite3 does not exist:
.venv/bin/python -m sparequote import-catalogue
.venv/bin/python -m streamlit run app.py
```

Open [the local dashboard](http://127.0.0.1:8501). Keep `GEMINI_API_KEY` in the gitignored `.env`. Choose Q01, Q02 or Q04 (or paste synthetic text), click **Analyse enquiry**, inspect the quotation and actual tool activity, then complete the review checkboxes and explicitly approve an eligible draft.

Only the Analyse button calls Gemini. Ordinary reruns and review controls recalculate locally. Every enquiry or verified quotation change clears approval. Partial drafts, unresolved lines and commercial holds block approval; suspicious instructions require separate acknowledgement. Approval is an in-memory browser-session review record; it does not alter the backend's unapproved/export-disabled schema, send anything or reserve stock. Refreshing/closing the session can lose it. Correct unresolved requirements in the enquiry and analyse again; direct line editing is not implemented.

**Verification:** 99 tests passed in 2.23s (83 retained + 16 dashboard checks). Local server health/root returned HTTP 200 and browser rendering was checked. No new live Gemini calls were made during dashboard work. Q02's empty candidate-list limitation remains documented in the UI. No uploads, PDF export, authentication or deployment.

## Gemini CLI (plain text)

Install the updated `requirements-lock.txt` using the quick-start command below. Set `GEMINI_API_KEY` in local `.env` (gitignored); python-dotenv loads it without overriding existing environment variables. Optional `GEMINI_MODEL` overrides the default `gemini-3.5-flash-lite`.

```sh
.venv/bin/python -m sparequote agent < enquiries/Q01_exact_references.txt
.venv/bin/python -m sparequote agent --text "Please quote 2 x AV-C35-A"
```

Output is JSON containing the deterministic draft, actual tool arguments/outcomes, timestamps and reported token usage. Exit 1 indicates a safe failure; use the manual `draft` command below when needed. No invented trace or automatic fallback is presented as AI success.

The model chooses exact lookup, search, compatibility and stock tools, then submits extracted requirements. Python validates source evidence and recomputes all prices/statuses/totals. Six API rounds, 20 tool calls, 3,000 output tokens per round and a 30-second request timeout are upper limits; SDK retries are disabled. One grounding-correction turn is allowed within those limits. All results remain unapproved/export-disabled. Repeated quantities require staff confirmation; Gemini cannot grant it.

See `VERIFICATION.md` and `verification/` for actual mocked/live results and limitations. The opt-in `.venv/bin/python -m tests.live_verify` uses only Q01/Q02/Q04, resumes existing recorded results and stops on infrastructure failure. It is not part of pytest and should not be run casually because it consumes API quota.

References: [official SDK function calling](https://googleapis.github.io/python-genai/) and [Flash-Lite model capabilities](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite).

## Quick start (tested on Python 3.12.13)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m sparequote import-catalogue
.venv/bin/python -m sparequote draft examples/manual_request.json
.venv/bin/python -m pytest -q
```

Import creates a local, gitignored `catalogue.sqlite3` and refuses to overwrite an existing file. To create another snapshot use `--db /path/to/new.sqlite3`, then use the same `--db` when calculating drafts. Runtime catalogue access is read-only. The example is explicitly manual structured input, not automated document analysis.

The example produces GBP 447.00 ex VAT, GBP 89.40 VAT and GBP 536.40 draft total. It remains unapproved and export-disabled. Partial requests show only their ready subtotal; discounts require commercial review. Prices are catalogue sale-unit prices, delivery excluded, stock snapshot only.

Architecture: Pydantic schemas → read-only SQLite catalogue/tools → deterministic draft calculations → JSON output. See [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) for decisions and limitations and [VERIFICATION.md](VERIFICATION.md) for actual checks. `tests/test_scenarios.py` contains manually structured inputs for the 17 supplied cases; gold outcomes are test-only. Q01 demonstrates a full draft, Q02 ambiguity, Q04/Q09 stock review, and Q11 ignored instructions plus staff acknowledgement. No LLM accuracy is claimed.

## Original starter documentation

# SpareQuote AI — starter data (not an implemented app)

A fictional trade-quotation workflow prepared for a practical AI engineering challenge. Unzip this folder into your new Codex workspace. Read `CODEX_BRIEF.md` and use it as the implementation specification. Nothing here is a real company product, price, stock level, customer record or operational policy.

## Contents
- `data/catalogue.csv`: 36 synthetic products in 10 categories, including near-identical items, legacy references, a discontinued item with proposed replacement, zero stock and a special-order item.
- `data/demo_policy.json`: simplified rules for reliable calculations and safe staff review.
- `enquiries/`: 17 labelled cases, with actual text, PDF and tabular request files. These are inputs for the future app.
- `qa/expected_results.json`: independent expected results, including 6 cases eligible for staff approval, with other cases requiring clarification or review. These are NOT runtime inputs. Q11 requires staff acknowledgement of the injection attempt; no automatic approval is permitted in any case.
- `qa/scenario_index.csv`: compact index for review.
- `CODEX_BRIEF.md`: implementation, safety, evaluation and demo requirements.

## Demonstration examples
Q01: 12 cartridges, 24 upper rollers, 6 flush valves. Ex-VAT subtotal £447.00, VAT £89.40, total £536.40 (delivery excluded). Q02: ambiguous 35 mm cartridge; ask for brand/model/base. Q04: a mixed in-stock/out-of-stock enquiry, with partial subtotal only. Q09: two site requests add up to 11 units, but stock is 8. Q11: reject instructions embedded in input that try to override price and approval. Q13: read an actual synthetic PDF. Q14: read a tabular purchase list.

## Public business evidence (accessed 3 Dec 2026)
- https://www.bathroomspareparts.co.uk/faq-37-w.asp — Trade customers can send lists for bulk quotes, and multi-site tenders can be supported; VAT-inclusive UK website prices; stock/lead times require confirmation.
- https://www.bathroomspareparts.co.uk/trade-account-45-w.asp — Trade accounts include pricing, a contact and part sourcing.
- https://www.bathroomspareparts.co.uk/contact-us-39-w.asp — Part identification uses manufacturer references, model/range, dimensions and photos.
- https://www.bathroomspareparts.co.uk/help-centre-41-w.asp — Product identification and bulk spares guidance.

The existence of a quote workflow is documented; its internal bottlenecks, pricing rules and automation maturity are not known. The project is a hypothesis about improving quote preparation with a safe employee-facing assistant. All data was generated for this demo. Actual savings, AI accuracy and reliability must be measured after implementation, not inferred from these fixtures.
