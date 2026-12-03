# SpareQuote AI — project context

## Current phase: Streamlit dashboard (Phase 2B)

`app.py` provides a professional local quotation workflow: synthetic sample selector (Q01/Q02/Q04), paste input, explicit analysis, complete/partial totals, matched-product table, extracted source evidence, unresolved questions, actual tool activity and staff approval controls. `sparequote/dashboard.py` is a thin adapter over the unchanged agent/backend. Streamlit 1.68.0 is pinned; `.streamlit/config.toml` uses a restrained light theme, disables telemetry and binds to loopback.

Launch: `.venv/bin/python -m streamlit run app.py`, then http://127.0.0.1:8501. Install the updated requirements-lock.txt first; import the catalogue only if its local database is absent. Existing `.env` credentials are loaded by the agent, never rendered.

Agent calls happen only on an explicit button click. Session state retains the actual result; all review reruns revalidate locally through the existing engine. Approval is a separate session-only staff review record bound to an enquiry/draft fingerprint. Input/sample changes, a new analysis, changed verified output or revoked acknowledgements clear approval. Unresolved/partial/commercial-review cases cannot be approved; suspicious instructions need acknowledgement. Backend approval/export flags stay false, and no fulfilment capability exists.

Actual verification: **99 passed in 2.23s**, including all 83 prior tests and 16 new UI/adapter checks. Streamlit AppTest used mocked agent outputs, never fabricated runtime activity. Local Streamlit server started; health and root returned HTTP 200; browser rendering checked. Initial sandbox port binding was denied; authorized local launch succeeded. No live Gemini calls or additional API tokens consumed this phase.

Limitations: Q02 candidate recall unchanged; human source review remains essential. Approval is not durable, authenticated or an audit log. No direct line editing: correct the enquiry and explicitly reanalyse. No uploads, PDF export, authentication or deployment. Dashboard is ready for manual demonstration testing; stop here.

## Previous phase: Gemini integration (Phase 2A)

Phase 2 reuses the unchanged catalogue, tools, schemas and financial engine. `sparequote/agent.py` adds genuine manual SDK function dispatch, grounded extraction, one bounded correction turn, traces/usage and safe errors. CLI `agent` accepts plain text through stdin or `--text`. Dependencies: google-genai 3.7.0 and python-dotenv 1.2.4, pinned with the complete environment. `.env` is ignored and no credentials are logged. Default model: gemini-3.5-flash-lite; configurable through GEMINI_MODEL.

Limits: six model rounds, 20 tool calls, 3,000 output tokens/round, 30-second HTTP timeout, no SDK retries. Human approval remains required. Duplicate separation cannot be granted by the model. Search queries have internal metadata; final extracted lines require verbatim source evidence. Only synthetic enquiries/catalogue data are sent to Gemini.

Final automated suite: **83 passed in 0.49s**, comprising all 63 original tests plus 20 mocked integration checks. Live results are recorded separately in VERIFICATION.md and verification/*.json, including failed attempts.

Remaining limitations: model extraction can omit requirements or misinterpret category/context; evidence checks are conservative, not proof of semantic completeness. Human source review is essential. Grounding errors can fail closed after one correction. No general document ingestion, Streamlit, exports or deployment. Next phase should improve extraction evaluation/source coverage before UI work.

The following Phase 1 record is retained as historical context; its statements about unimplemented Gemini and unrun live tests describe that phase only.


## Product objective
Internal operational quotation copilot for the Bathroom Spare Parts AI Automation & Development Specialist interview challenge. Convert unstructured requests into catalogue-grounded drafts for employee review. This is a synthetic prototype, not a chatbot or an official company integration. No internal systems, live catalogue, communications, orders or stock reservations are accessed.

## Phase 1 architecture and decisions
- Python 3.12.13; Pydantic 2.12.5; pytest 9.0.2. Direct dependencies pinned in requirements.txt; complete tested environment pinned in requirements-lock.txt.
- `sparequote/schemas.py`: strict, extra-field-forbidding Pydantic input/output schemas, evidence/source preservation, catalogue matches, clarification requirements and review statuses. Missing and invalid quantities are retained for review instead of silently repaired.
- `sparequote/catalogue.py`: validate the supplied CSV before exclusive database creation. Indexed normalized references map to validated product JSON in SQLite. Runtime connections use URI `mode=ro` and `query_only`; lookups use parameters. Import never overwrites an existing snapshot.
- `sparequote/tools.py`: exact and legacy lookups, description/structured search, compatibility checks, discontinued detection, quantity validation and combined stock checks. Unknown explicit references never fall back to fuzzy matches. Unknown specification values never establish compatibility.
- `sparequote/quotation.py`: recompute lines from catalogue evidence; caller cannot supply prices, stock or approval. Deterministic Decimal calculations with ROUND_HALF_UP VAT once on subtotal. The supplied demo policy is validated against the supported rules and unsupported changes fail closed.
- `sparequote/__main__.py`: functional local import and structured manual-entry draft CLI. This is not an agent and does not extract natural-language requests.
- `tests/`: unit and integration tests. The gold QA file is read only by tests. Independently transcribed structured requests model a future extraction boundary; no application code branches on enquiry IDs or fixture names.

## Resources inspected and integrity
Read README.md and CODEX_BRIEF.md completely, all text enquiries, CSV purchase list and QA files. Inspected the supplied PDF text content and XLSX worksheet XML; their purchase rows match the manually transcribed test inputs. All 17 scenarios and the alternate XLSX exist. Catalogue validation/import confirms 36 products across 10 categories, unique references including aliases, valid prices/counts/statuses, and resolvable replacement links. No supplied dataset or expected QA outcome was modified or regenerated.

## Completed functionality
- Read-only catalogue snapshot (`catalogue.sqlite3`, generated locally and gitignored).
- Exact SKU/manufacturer lookup and legacy resolution; conservative candidate search with explicit evidence thresholds.
- Conflict precedence over exact-reference readiness; undocumented evidence requires clarification.
- Discontinued items propose only the documented replacement for review; special orders and insufficient stock cannot be ready.
- Known separate requests aggregate by resolved SKU, including aliases, before stock checking. Repeated lines without explicit separation confirmation require clarification. Both original source lines are retained.
- Positive integer sale-unit validation; no pack conversion. Missing quantity is `clarify`; malformed/negative/fractional quantities are `invalid_qty`.
- Ready-only partial subtotal; unresolved lines or discount review suppress full totals. All totals are demonstration draft totals, never payable approval.
- Basic suspicious-instruction and discount flags from evidence/text; price and policy are never extracted from document content. Suspicious instructions require staff acknowledgement.
- Every output remains unapproved and export-disabled. No approval, export or external-action capability exists in this phase.

## Actual verification (3 December 2026)
- Initial suite: `59 passed in 0.11s`.
- Final expanded suite: `.venv/bin/python -m pytest -q` → **63 passed in 0.27s**.
- All 17 supplied scenarios passed with manually structured inputs, including allowed preservation of two lines in Q09/Q17.
- Import CLI → `Imported 36 products`.
- Draft CLI smoke check → subtotal GBP 447.00; VAT GBP 89.40; total GBP 536.40; approved=false; export_allowed=false.
- Q11 is eligible for staff approval as specified by the supplied gold data, while review_status remains needs_review and acknowledgement is required. This distinction reconciles fixture eligibility with the brief's prohibition on automatic approval.
- No test failures occurred. Initial dependency download failed due to sandbox DNS; the permitted network retry succeeded. No Gemini/live API, document parser or UI tests were run. These tests do not measure LLM extraction accuracy.

## Known limitations
- No document ingestion, Gemini agent, Streamlit interface, export, approval workflow or deployment. PDF/XLSX inspection is not an implemented parser.
- Matching uses literal description tokens and explicit structured evidence, not semantic understanding. Extraction must populate explicit model/specification conflicts; arbitrary prose is not parsed here.
- Description-only readiness requires one candidate plus category and either documented model or brand with at least two documented specifications. This conservative heuristic may request more clarification than a human expert.
- Suspicious-instruction regexes are illustrative and not comprehensive security detection. Safety depends on trusted server recomputation, restricted schemas, fixed policy and absence of side-effect tools; not on detecting every attack phrase.
- `separate_demand_confirmed` must come from trusted staff/application logic in the next phase, not unchecked model assertions. Request validation and evidence coverage remain the future ingestion boundary's responsibility.
- Blank optional catalogue values remain unknown. Required identity/price/stock fields must be present for import; records with unknown required commercial fields are rejected rather than assigned invented values.
- SQLite is a static synthetic stock snapshot. No concurrency, reservations, live stock, authentication or production integration is claimed.
- No business time savings or model accuracy measured. Development wall time was not independently tracked. No paid model calls were made; API billing was not queried.

## Next implementation phase
Add bounded TXT/PDF/CSV/XLSX ingestion and source references, then genuine Gemini function calling using the official SDK, bounded tool calls and validated server-side recalculation. Keep deterministic manual entry for API failures. Add a Streamlit operations dashboard with explicit staff edits, revalidation, suspicious-instruction acknowledgement and final approval. Export and live evaluation should be separate later acceptance work. Phase 1 stops before any of these are implemented.

## Phase 2 live outcome
Final live Q01 and Q04 passed product/quantity/status/financial/approval checks. Q02 correctly clarified with no totals but missed the three expected candidates (returned none). Preserve this known candidate-recall limitation. Actual traces, including failed attempts, are in `verification/`; total recorded usage was 14,903 reported tokens across 15 attempted API requests. No more live tests planned in this phase. API billing not measured. Improve grounded extraction and candidate recall next; human review is still mandatory.

## Phase 3: Bulk file ingestion, reconciliation and quality-focused dashboard (3 December 2026)

`sparequote/ingest.py` adds CSV/XLSX/TXT upload parsing and sanitisation: alias-based column detection (SKU/Reference/Part Number, Qty/Units/Quantity, description), manual column mapping, worksheet selection, genuinely empty rows removed, and repeated headers, subtotal/total rows, merged cells, hidden rows, formula-based values and price-like columns (ignored; prices only ever come from the catalogue) all surfaced rather than silently discarded. Leading zeros in references are preserved; quantities that are not clean integers are preserved verbatim for the engine to reject. Limits: 2 MB, 5,000 grid rows, 200 product rows. PDF/JSON ingestion is deferred. Sanitisation does not guarantee error-free files.

`sparequote/reconcile.py` processes imported rows deterministic-first: referenced rows never reach Gemini; description-only rows get one bounded agent call and fall back to staff-clarification placeholders if interpretation is unavailable. Distinct purchase-list rows are separate order lines by construction, so the application (never the model) sets separate_demand_confirmed, enabling the engine's combined stock validation. Every source row is reconciled by source ID (accounted exactly once; missing/duplicate/invented IDs and quantity/reference mismatches are detected), and a failed reconciliation blocks approval via `dashboard.can_approve_import`. `dashboard.quotation_csv` provides the staff-side CSV download of an approved draft with formula-injection neutralisation; the backend draft remains export-disabled.

`app.py` is reorganised into four visible stages (Import, Validate, Analyse, Review) with prominent sample buttons (Bulk quotation Q14, Ambiguous product request Q02, Insufficient stock Q04; QA identifiers secondary), an import preview with detected columns, excluded rows and reasons, staff confirmation when the import structure is uncertain, and a plain-language quotation quality summary. All previous safeguards, credential redaction and diagnostic error display are preserved.

Verification (independent review environment, clean venv from requirements-lock.txt, no pre-existing database): **127 passed** — the 103 previous tests (two sample-selector UI tests adapted to the new buttons with identical assertions) plus 24 new tests covering ingestion edge cases, reconciliation failures, combined stock, prompt injection in imported content, approval blocking, a 60-line bulk order, the CSV download guard and the bulk UI flow. No live Gemini calls were made.

## Phase 4: PDF and JSON ingestion (3 December 2026)

`sparequote/ingest.py` now also parses text-based PDFs (via pypdf) and the documented JSON structure. PDF extraction is line-based and layout-dependent by nature: it preserves page numbers and original line text, uses page-aware source IDs (P{page}L{line}), treats the number immediately after a reference as that item's quantity, excludes repeated headers, totals and document headings with recorded reasons, and keeps product wording without a recognisable reference for the bounded interpretation path rather than dropping it. Scanned/image-only PDFs (no text layer), password-protected PDFs and corrupted files fail with clear staff-facing messages; OCR is intentionally not implemented. PDF imports always require staff confirmation of items and quantities. JSON uploads follow the template structure (`{"items": [{"id"?, "reference"?, "description"?, "quantity"}]}` or a bare list), are validated with Pydantic (whole-number quantities of at least 1, unique ids, no unsupported fields), preserve caller-supplied ids as source identifiers, and flow through the same reconciliation pipeline; a downloadable template is offered beside the uploader. No claim is made of complete extraction accuracy for arbitrary PDF layouts.

Verification (clean venv from requirements-lock.txt, no pre-existing database): **153 passed** — the 127 previous tests (one download-button assertion updated for the new template button) plus 26 new PDF/JSON tests covering the Q13 fixture end-to-end (140.50 / 28.10 / 168.60), multi-page documents with repeated headers, missing quantities, description-only lines, scanned/corrupt/encrypted PDFs, page and size limits, prompt injection in both formats, JSON structure validation and duplicate ids. No live Gemini calls were made.

## Phase 5: Upload state-management fix and usability corrections (3 December 2026)

Manual acceptance testing found that an uploaded Q13 PDF could be confirmed but analysis never produced a visible quotation. Root cause, reproduced before fixing: the uploader assigned `import_key` immediately before calling `reset_import()`, which deletes `import_key` — so every rerun looked like a new upload, re-imported the file, and wiped confirmation, results and approval, leaving Analyse disabled. Upload identity is now a content fingerprint (file name + SHA-256 of the bytes, so a different file with the same name and size is still new), tracked in a separate `upload_key` that resets never remove; the import identity is written after the reset, not before. A file resting in the uploader no longer re-imports itself or overrides a chosen sample, clearing the file clears its import, and confirmation, results and approval persist across ordinary reruns but reset when the input actually changes.

Usability: the three input modes (Try a sample / Upload a file / Paste an enquiry) are labelled separately; the pasted-text area is disabled with an explanation while a file import is active; column mapping shows only for CSV/XLSX; the PDF confirmation button reads "Confirm extracted items"; disabled Analyse/Approve states carry explicit reasons; a "Current stage" line tracks Import/Validate/Analyse/Review; analysis shows a spinner and an explicit success or warning notice on completion; HTTP 503 from the AI service now explains the temporary unavailability and offers an explicit manual retry (no automatic retries were added). The supported-format text lists all five formats, and `.streamlit/config.toml` sets maxUploadSize to 2 so the uploader's own hint matches the enforced 2 MB limit.

Verification (clean venv from requirements-lock.txt, no pre-existing database): **161 passed** — the 153 previous tests plus 8 new regression tests that drive the real file_uploader widget (tests/test_upload_state.py), including the complete Q13 workflow Upload → Confirm extracted items → Analyse (£168.60) → Review → Approve → Download with Gemini asserted unused, replacement and same-name-different-content uploads, file clearing, sample/upload switching, approval invalidation and the 503 message.

## Phase 6: Theme system, accessibility and workspace polish (3 December 2026)

The old static stylesheet hardcoded a light page background while native widgets followed the viewer's own Streamlit theme, producing the mixed light/dark, low-contrast interface found in acceptance testing. It is replaced by `sparequote/theme.py`: one stylesheet template generated from a navy/teal/neutral palette per mode, covering the app background, sidebar, buttons (including primary and disabled states), the file uploader, text inputs, checkboxes, expanders, alerts, metrics, dataframes and the progress steps, so light and dark never mix. An Appearance radio in the sidebar (Light/Dark) selects the palette; it is ordinary widget state, so switching never resets imports, results or approval and never calls the agent. All palette pairs used for text meet WCAG AA 4.5:1 (verified numerically in tests). `.streamlit/config.toml` now also carries a matching light base theme so native widgets boot coherently before the stylesheet applies; dark mode is delivered by the app stylesheet (Streamlit's native base theme is a server-start setting).

The stage indicator is now a visual progress control (Import, Validate, Analyse, Review pills with completed and current states) plus an explicit "Next step" line. It is rendered into a placeholder at the end of the script from the run's final state, fixing the lag where a successful analysis still showed "Analyse" until the next interaction: it now shows Review in the same run. Redundant explanatory text was trimmed (sidebar step list, intro line).

Verification (clean venv from requirements-lock.txt, no pre-existing database): **189 passed** — the 161 previous tests plus 28 new theme tests (24 WCAG contrast checks, stylesheet completeness, stage transitions ending at Review, and a full Q13 upload/approve flow preserved across Light→Dark→Light switches with Gemini asserted unused).
Visual verification was performed in a real headless Chromium browser (Playwright) against the running app — not AppTest: the full Q13 flow (upload, confirm, analyse to £168.60, approve) and the Q14 bulk flow (£261.36) were driven end to end and screenshotted in both themes, including a Light→Dark switch mid-flow with results and approval preserved. Two defects found from the screenshots were fixed in this phase: alert containers kept a native light frame in dark mode (now coloured per alert kind), and the Glide data grid cannot be recoloured by CSS on a canvas, so the three data tables (import preview, excluded rows, quotation lines) now render as native HTML tables styled by the theme.
