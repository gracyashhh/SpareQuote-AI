"""Ingestion tests with independently specified expectations.

Fixtures Q14 (CSV + XLSX) are the supplied synthetic purchase lists; their
expected rows come from qa/expected_results.json (AV-V20-H x10, AV-V20-C x10,
NW-S6-900 x6), not from the implementation.
"""
import io
from pathlib import Path

import pytest

from sparequote import ingest
from sparequote.ingest import IngestError, parse_upload

ROOT = Path(__file__).resolve().parents[1]
ENQUIRIES = ROOT / "enquiries"


def xlsx_bytes(build, sheet="Sheet"):
    import openpyxl
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = sheet
    build(ws)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_q14_csv_fixture_rows():
    result = parse_upload("Q14.csv", (ENQUIRIES / "Q14_spreadsheet_purchase_list.csv").read_bytes())
    assert result.format == "csv"
    assert not result.needs_confirmation
    assert [(row.reference, row.quantity) for row in result.rows] == [("AV-V20-H", 10), ("AV-V20-C", 10), ("NW-S6-900", 6)]
    assert result.excluded == ()
    assert [row.source_id for row in result.rows] == ["R2", "R3", "R4"]


def test_q14_xlsx_fixture_rows():
    result = parse_upload("Q14.xlsx", (ENQUIRIES / "Q14_spreadsheet_purchase_list.xlsx").read_bytes())
    assert result.format == "xlsx"
    assert [(row.reference, row.quantity) for row in result.rows] == [("AV-V20-H", 10), ("AV-V20-C", 10), ("NW-S6-900", 6)]
    assert result.excluded == ()


def test_blank_rows_and_irregular_headers():
    data = b" Part Number , Qty , Description \n\nAV-C35-A,2,Cartridge\n   \nNW-R23-T, 3 ,Roller\n"
    result = parse_upload("messy.csv", data)
    assert not result.needs_confirmation
    assert [(row.reference, row.quantity) for row in result.rows] == [("AV-C35-A", 2), ("NW-R23-T", 3)]
    assert [row.reason for row in result.excluded] == ["Empty row", "Empty row"]


def test_leading_zero_reference_preserved():
    result = parse_upload("zeros.csv", b"Reference,Quantity\n007123,4\n")
    assert result.rows[0].reference == "007123"
    assert result.rows[0].quantity == 4


def test_missing_and_incorrect_quantities_preserved_for_review():
    result = parse_upload("qty.csv", b"Reference,Quantity\nAV-C35-A,\nNW-R23-T,two\nCL-F2-D,2.5\n")
    assert [row.quantity for row in result.rows] == [None, "two", "2.5"]
    assert [row.quantity_raw for row in result.rows] == [None, "two", "2.5"]


def test_repeated_header_and_subtotal_rows_excluded_with_reasons():
    data = (b"Reference,Quantity\nAV-C35-A,2\nReference,Quantity\nNW-R23-T,3\nSubtotal,,\n")
    result = parse_upload("repeat.csv", data)
    assert [row.reference for row in result.rows] == ["AV-C35-A", "NW-R23-T"]
    assert [row.reason for row in result.excluded] == ["Repeated header row", "Subtotal/total row (not a product line)"]


def test_price_column_is_ignored_and_reported():
    result = parse_upload("prices.csv", b"Reference,Quantity,Unit Price\nAV-C35-A,2,0.01\n")
    assert result.rows[0].reference == "AV-C35-A"
    assert any("ignored" in warning for warning in result.warnings)


def test_headerless_file_requires_confirmation():
    result = parse_upload("bare.csv", b"AV-C35-A,2\nNW-R23-T,3\n")
    assert result.needs_confirmation
    assert result.mapping_source == "assumed"
    assert [(row.reference, row.quantity) for row in result.rows] == [("AV-C35-A", 2), ("NW-R23-T", 3)]


def test_manual_mapping_resolves_uncertainty():
    data = b"Code,Amount\nAV-C35-A,2\n"
    result = parse_upload("manual.csv", data, mapping={"reference": 0, "quantity": 1})
    assert not result.needs_confirmation
    assert result.mapping_source == "manual"
    assert result.rows[0].reference == "AV-C35-A" and result.rows[0].quantity == 2


def test_multiple_worksheets_and_hidden_rows():
    def build(ws):
        ws.append(["Reference", "Quantity"])
        ws.append(["AV-C35-A", 2])
        ws.append(["NW-R23-T", 3])
        ws.row_dimensions[3].hidden = True

    import openpyxl
    book = openpyxl.Workbook()
    first = book.active
    first.title = "Cover"
    first.append(["Notes"])
    ws = book.create_sheet("Order")
    build(ws)
    out = io.BytesIO()
    book.save(out)
    result = parse_upload("multi.xlsx", out.getvalue(), sheet="Order")
    assert result.sheets == ("Cover", "Order")
    assert result.sheet == "Order"
    assert [(row.reference, row.hidden) for row in result.rows] == [("AV-C35-A", False), ("NW-R23-T", True)]
    assert any("hidden" in warning for warning in result.warnings)


def test_merged_cells_and_formula_values_flagged():
    def build(ws):
        ws.append(["Reference", "Quantity"])
        ws.merge_cells("A1:B1")
        ws.append(["AV-C35-A", 2])
        ws.append(["NW-R23-T", "=1+2"])

    result = parse_upload("merged.xlsx", xlsx_bytes(build))
    assert any("Merged cells" in warning for warning in result.warnings)
    formula_row = result.rows[1]
    assert formula_row.formula_cells  # flagged for verification
    assert formula_row.quantity is None  # no cached value: never invented
    assert any("Formula-based values" in warning for warning in result.warnings)


def test_corrupt_unsupported_empty_and_oversize_files_fail_safely():
    with pytest.raises(IngestError):
        parse_upload("broken.xlsx", b"this is not a spreadsheet")
    with pytest.raises(IngestError):
        parse_upload("list.pdf", b"%PDF-1.4 anything")
    with pytest.raises(IngestError):
        parse_upload("empty.csv", b"  \n")
    with pytest.raises(IngestError):
        parse_upload("empty.txt", b"")


def test_oversize_limit(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_BYTES", 10)
    with pytest.raises(IngestError):
        parse_upload("big.csv", b"Reference,Quantity\nAV-C35-A,2\n")


def test_txt_upload_becomes_enquiry_text():
    result = parse_upload("note.txt", "Please quote 2 x AV-C35-A".encode())
    assert result.format == "txt"
    assert "AV-C35-A" in result.text
