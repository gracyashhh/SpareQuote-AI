# Phase 1 verification

Date: 3 December 2026 (Europe/London). Python: 3.12.13.

## Automated tests
Command: `.venv/bin/python -m pytest -q`

Final result: **63 passed in 0.27s**. Initial 59-test suite passed in 0.11s; four additional integrity/stock/CLI checks were then added and the complete suite rerun. No failing tests or edited expected outcomes.

Coverage includes all 17 supplied scenarios via independently transcribed structured requests; aliases; SQL injection; read-only SQLite enforcement; invalid/missing quantities and coercion prevention; ambiguous/single-candidate evidence; unknown codes/specifications/models; combined alias stock; special orders/discontinued products; Decimal VAT rounding; partial/empty drafts; caller price/approval rejection; policy tampering; corrupt catalogue imports; overwrite prevention; required resource presence; CLI end-to-end import and calculation.

## CLI checks
- `.venv/bin/python -m sparequote import-catalogue` → `Imported 36 products`.
- `.venv/bin/python -m sparequote draft examples/manual_request.json` → subtotal `447.00`, VAT `89.40`, total `536.40`; approval and export false. The same flow is asserted by the CLI integration test using a temporary database.

## Resource inspection
All supplied TXT/CSV and QA content read. The Q13 PDF text stream contains CL-F3-D × 3, AV-A24 × 10 and CL-H100 × 2. Q14 XLSX worksheet contains the same reference/quantity rows as its CSV. This inspection is not parser implementation/testing. Source resources were left untouched; `RESOURCE_MANIFEST.sha256` records their current checksums for later comparison.

## Scope and limitations
No Gemini/API evaluation, extraction accuracy measurement, document ingestion tests, Streamlit smoke tests, export or deployment checks: those features are intentionally deferred. All tests are local deterministic tests, not evidence of production reliability or business savings. Suspicious-input detection is heuristic, while catalogue pricing, no automatic approval and absence of external actions are structural boundaries.

## Activity record
1. Read specification, catalogue, policy, enquiries and independent QA labels.
2. Created modular schemas, SQLite import/read access, deterministic tools/calculation and manual CLI.
3. Created a local virtual environment. Sandbox dependency download failed; authorized network retry installed pinned dependencies successfully.
4. Ran initial tests and actual import; all passed.
5. Added resource/alias/CLI regressions and ran complete tests and draft smoke check; all passed.
6. Documented setup, decisions, actual results and deferred scope. No external services or company systems were accessed; no messages sent or orders/reservations made. No model API calls made. Development time and billing were not independently measured.

Tools used: local shell/Python, pip, SQLite, Pydantic and pytest. Standard-library ZIP/XML and ASCII85/zlib inspection used to examine supplied tabular/PDF sample content. No subagents or fabricated agent traces.

# Phase 2 — Gemini function calling (3 December 2026)

## Automated checks (mocked API, no live calls)
Final `.venv/bin/python -m pytest -q`: **83 passed in 0.49s**. All original 63 tests preserved; 20 new mocked SDK integration checks cover real dispatch/history, lookup/search/compatibility/stock, grounding, injection, rejection of financial overrides, missing credentials, provider errors, budgets and one correction turn. `pip check`: no broken requirements. Supplied resource SHA-256 checks passed unchanged; `.env` is gitignored and untracked.

## Live verification (separate from pytest)
Model: `gemini-3.5-flash-lite`, google-genai 3.7.0. Only Q01, Q02 and Q04 were used. Full actual traces, provider-reported usage and timestamps are retained in `verification/*.json`.

| Final case | Actual result | API requests | Reported total tokens |
|---|---|---:|---:|
| Q01 | Three correct products/quantities, ready; £447.00 subtotal, £89.40 VAT, £536.40 total | 3 | 4,224 |
| Q02 | Clarify; £0.00 ready subtotal, no final totals. **Candidate-list check failed:** zero candidates instead of three | 2 | 1,877 |
| Q04 | Correct products/quantities; ready + stock_review; £42.50 partial subtotal, no final totals | 3 | 3,340 |

All drafts were unapproved/export-disabled. Q01/Q04 pass the recorded checks. Q02 passes clarification/status/financial checks but not full candidate acceptance. The model's description/search requirements can overfilter the literal backend search; human review remains necessary. No claim of 3/3 full live accuracy.

Earlier attempts are preserved, not counted as successes: initial Q01 performed three real lookups then failed on the second API round; the error was generic and its precise provider cause was not retained. Corrected function-response content role from tool to user. Next Q01/Q04 submissions copied catalogue attributes into customer requirements and were rejected; Q02 search omitted extraction metadata. Search now supplies internal metadata and rejected submissions receive one bounded correction with no relaxation of grounding. The final run above verifies those changes; no further live calls were made.

Across all recorded attempts: 15 API requests attempted, **14,903 reported tokens** (includes repeated context; usage for failed requests may be unavailable). Actual billed cost was not queried or inferred. No credentials exposed, no company systems accessed, no fulfilment actions.

## Remaining limits
Conservative evidence checks do not guarantee complete extraction or correct semantic interpretation. Unknown/missing requirements may still need staff edits. Q02 candidate recall needs improvement before a polished demo. The CLI has explicit safe failures/manual-entry alternative; no Streamlit, document upload, export or deployment work was added.


# Phase 2B — Streamlit dashboard (3 December 2026)

- Final automated suite: **99 passed in 2.23s**; all previous 83 retained. Sixteen dashboard/adapter checks cover sample selection, rerun call counts, complete/partial totals, error recovery, credential redaction, Q02 limitation messaging, approval eligibility/acknowledgement and resets after text/sample/quotation changes or reanalysis. Agent calls are mocked only in these tests.
- Actual local smoke check: Streamlit 1.68.0 started on 127.0.0.1:8501; `/_stcore/health` and `/` returned HTTP 200. Browser displayed the title, synthetic-data notice, enquiry input, disabled empty-input analysis button and initial overview without errors. Approval/result paths exercised by AppTest, not live Gemini in the browser.
- `pip check`: no broken requirements. `git diff --check`: clean. Supplied data and original backend/agent were not changed.
- Sandbox initially blocked binding the local port; authorized localhost launch succeeded. No new live Gemini calls were made. Prior live evidence and Q02's missing-candidate limitation remain unchanged.
- Human approval is session-only and bound to the current revalidated draft; it performs no export, communication, order or reservation. No uploads, PDF export, authentication or deployment added.
