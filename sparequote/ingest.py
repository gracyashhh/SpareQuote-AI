"""File ingestion for bulk enquiries: parse, sanitise, and account for every row.

Supported formats: .csv, .xlsx, .txt, .pdf (text-based) and .json. Sanitisation removes genuinely empty rows,
trims whitespace and records every exclusion with a reason; it does not guarantee
error-free processing, and potentially relevant product information is never
silently discarded. Original cell content and source row numbers are retained.
"""
import csv
import io
import json as _json
import re
from dataclasses import dataclass

MAX_BYTES = 2_000_000
MAX_GRID_ROWS = 5_000
MAX_PRODUCT_ROWS = 200  # Matches the CustomerRequest schema limit.
MAX_PDF_PAGES = 50

JSON_TEMPLATE = """{
  "items": [
    {"id": "L1", "reference": "AV-C35-A", "quantity": 2, "description": "35 mm ceramic mixer cartridge"},
    {"id": "L2", "reference": "NW-S6-900", "quantity": 1}
  ]
}
"""

REFERENCE_ALIASES = {"sku", "reference", "ref", "partnumber", "partno", "part",
                     "productcode", "productref", "code", "itemcode", "manufacturerref",
                     "manufacturerreference", "mfrref", "manufacturersku", "catalogueref", "stockcode"}
QUANTITY_ALIASES = {"qty", "quantity", "units", "unit", "amount", "count",
                    "quantityrequired", "requiredquantity", "noofunits", "orderquantity"}
DESCRIPTION_ALIASES = {"description", "product", "item", "name", "details",
                       "productdescription", "itemdescription", "productname"}
PRICE_ALIASES = {"price", "unitprice", "cost", "unitcost", "rate", "unitcostgbp", "pricegbp"}
ROLES = (("reference", REFERENCE_ALIASES), ("quantity", QUANTITY_ALIASES), ("description", DESCRIPTION_ALIASES))


class IngestError(ValueError):
    """Safe, staff-facing ingestion failure (no internal detail)."""


@dataclass(frozen=True)
class SourceRow:
    source_id: str
    row_number: int
    reference: str | None
    quantity: int | str | None
    quantity_raw: str | None
    description: str
    cells: tuple[str, ...]
    hidden: bool = False
    formula_cells: tuple[str, ...] = ()
    page: int | None = None

    @property
    def text(self):
        return ", ".join(cell for cell in self.cells if cell)


@dataclass(frozen=True)
class ExcludedRow:
    source_id: str
    row_number: int
    reason: str
    cells: tuple[str, ...]
    page: int | None = None


@dataclass(frozen=True)
class ImportResult:
    filename: str
    format: str
    sheet: str | None
    sheets: tuple[str, ...]
    columns: dict
    mapping_source: str  # "detected", "assumed", "manual"
    needs_confirmation: bool
    rows: tuple[SourceRow, ...]
    excluded: tuple[ExcludedRow, ...]
    warnings: tuple[str, ...]
    headers: tuple[str, ...] = ()
    text: str = ""  # TXT uploads: the enquiry text itself.


def _norm_header(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _parse_quantity(raw):
    """Integral values become ints; anything else is preserved verbatim for the
    engine to reject, never silently repaired."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if re.fullmatch(r"\d+", text):
        return int(text)
    try:
        number = float(text)
    except ValueError:
        return text
    return int(number) if number.is_integer() else text


def _display(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class _Grid:
    def __init__(self):
        self.rows = []          # list of (row_number, [display strings], hidden, [formula column indexes])
        self.sheets = ()
        self.sheet = None
        self.warnings = []


def _read_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IngestError("The file could not be read as text. Save it as UTF-8 CSV and try again.")
    if not text.strip():
        raise IngestError("The file is empty.")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    grid = _Grid()
    for number, raw in enumerate(csv.reader(io.StringIO(text), dialect), start=1):
        grid.rows.append((number, [cell.strip() for cell in raw], False, []))
    return grid


def _read_xlsx(data, sheet):
    try:
        import openpyxl
    except ImportError:
        raise IngestError("Spreadsheet support is unavailable: openpyxl is not installed.")
    try:
        values_book = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        formula_book = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    except Exception:
        raise IngestError("The spreadsheet could not be read. It may be corrupt or in an unsupported format.")
    grid = _Grid()
    grid.sheets = tuple(values_book.sheetnames)
    name = sheet if sheet in values_book.sheetnames else values_book.sheetnames[0]
    grid.sheet = name
    values_sheet = values_book[name]
    formula_sheet = formula_book[name]
    if values_sheet.merged_cells.ranges:
        grid.warnings.append("Merged cells detected (" + ", ".join(str(r) for r in values_sheet.merged_cells.ranges) +
                             "); only the top-left value of each merged range is used.")
    for row in values_sheet.iter_rows():
        number = row[0].row
        cells, formulas = [], []
        for cell in row:
            cells.append(_display(cell.value).strip())
            formula_cell = formula_sheet.cell(row=number, column=cell.column)
            if formula_cell.data_type == "f":
                formulas.append(cell.column - 1)
        hidden = bool(values_sheet.row_dimensions[number].hidden)
        grid.rows.append((number, cells, hidden, formulas))
    while grid.rows and all(not cell for cell in grid.rows[-1][1]):
        grid.rows.pop()  # Trailing blank padding carries no information.
    return grid


def _detect_mapping(header_cells):
    mapping, ambiguous = {}, []
    normalised = [_norm_header(cell) for cell in header_cells]
    for role, aliases in ROLES:
        hits = [i for i, name in enumerate(normalised) if name in aliases]
        if hits:
            mapping[role] = hits[0]
            if len(hits) > 1:
                ambiguous.append(role)
    ignored = [header_cells[i] for i, name in enumerate(normalised) if name in PRICE_ALIASES]
    return mapping, ambiguous, ignored


def parse_upload(filename, data, *, sheet=None, mapping=None):
    """Parse an uploaded file into an ImportResult. `mapping` optionally maps
    role -> column index (or None) as chosen by staff."""
    if len(data) > MAX_BYTES:
        raise IngestError("The file exceeds the 2 MB demonstration limit. Split it and upload in parts.")
    suffix = filename.rsplit(".", 1)[-1].casefold() if "." in filename else ""
    if suffix == "txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise IngestError("The file could not be read as text.")
        if not text.strip():
            raise IngestError("The file is empty.")
        return ImportResult(filename, "txt", None, (), {}, "detected", False, (), (), (), text=text)
    if suffix == "pdf":
        return _read_pdf(filename, data)
    if suffix == "json":
        return _read_json(filename, data)
    if suffix == "csv":
        grid = _read_csv(data)
        file_format = "csv"
    elif suffix == "xlsx":
        grid = _read_xlsx(data, sheet)
        file_format = "xlsx"
    else:
        raise IngestError("Unsupported file type. Supported formats: .csv, .xlsx, .txt, .pdf and .json.")
    if len(grid.rows) > MAX_GRID_ROWS:
        raise IngestError("The file has too many rows for one demonstration quotation.")

    warnings = list(grid.warnings)
    if len(grid.sheets) > 1:
        warnings.append(f"Workbook has {len(grid.sheets)} worksheets; '{grid.sheet}' is selected.")
    first_number, first_cells = grid.rows[0][0], grid.rows[0][1]
    detected, ambiguous, ignored = _detect_mapping(first_cells)
    if mapping is not None:
        columns = {role: idx for role, idx in mapping.items() if idx is not None}
        mapping_source = "manual"
        header_row = first_number if detected else None
    elif detected:
        columns, mapping_source = detected, "detected"
        header_row = first_number
        if ambiguous:
            warnings.append("More than one column matches " + ", ".join(ambiguous) + "; the first was used. Check the column mapping.")
        if "reference" not in columns or "quantity" not in columns:
            warnings.append("Some expected columns were not recognised. Check the column mapping before analysing.")
    else:
        # No recognisable header: assume reference, quantity[, description] only
        # when the first row already looks like data; staff must confirm.
        looks_like_data = any(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-]{2,}", cell or "") for cell in first_cells) and \
            any(_parse_quantity(cell) is not None and isinstance(_parse_quantity(cell), int) for cell in first_cells)
        columns = {"reference": 0, "quantity": 1} if looks_like_data else {}
        if len(first_cells) > 2 and looks_like_data:
            columns["description"] = 2
        mapping_source, header_row = "assumed", None
        warnings.append("No column headers were recognised; a column layout was assumed. Staff confirmation is required.")
    if ignored:
        warnings.append("Price-like columns were ignored (" + ", ".join(ignored) + "); prices always come from the catalogue.")
    needs_confirmation = mapping_source == "assumed" or "reference" not in columns or "quantity" not in columns
    if mapping is not None:
        needs_confirmation = "reference" not in columns or "quantity" not in columns

    header_signature = [_norm_header(cell) for cell in first_cells] if header_row is not None else None
    rows, excluded = [], []
    formula_rows, hidden_count = [], 0
    for number, cells, hidden, formulas in grid.rows:
        source_id = f"R{number}"
        if header_row is not None and number == header_row:
            continue
        if all(not cell for cell in cells):
            excluded.append(ExcludedRow(source_id, number, "Empty row", tuple(cells)))
            continue
        if header_signature is not None and [_norm_header(cell) for cell in cells] == header_signature:
            excluded.append(ExcludedRow(source_id, number, "Repeated header row", tuple(cells)))
            continue
        reference = None
        if "reference" in columns and columns["reference"] < len(cells):
            reference = cells[columns["reference"]] or None
        labelled = [i for i, cell in enumerate(cells)
                    if re.match(r"(?i)^(sub\s*)?total\b|^grand\s+total\b", cell.strip())]
        if labelled and (reference is None or columns.get("reference") in labelled):
            excluded.append(ExcludedRow(source_id, number, "Subtotal/total row (not a product line)", tuple(cells)))
            continue
        quantity_raw = None
        if "quantity" in columns and columns["quantity"] < len(cells):
            quantity_raw = cells[columns["quantity"]] or None
        if "description" in columns and columns["description"] < len(cells):
            description = cells[columns["description"]]
        else:
            used = {columns[role] for role in ("reference", "quantity") if role in columns}
            description = " ".join(cell for i, cell in enumerate(cells) if i not in used and cell)
        if hidden:
            hidden_count += 1
        formula_labels = tuple(
            (first_cells[i] if header_row is not None and i < len(first_cells) and first_cells[i] else f"Column {i + 1}")
            for i in formulas)
        if formulas:
            formula_rows.append(number)
        rows.append(SourceRow(source_id, number, reference, _parse_quantity(quantity_raw), quantity_raw,
                              description, tuple(cells), hidden, formula_labels))
    if len(rows) > MAX_PRODUCT_ROWS:
        raise IngestError(f"The file contains more than {MAX_PRODUCT_ROWS} product rows. Split it into smaller lists.")
    if hidden_count:
        warnings.append(f"{hidden_count} hidden row(s) were included and flagged, not discarded.")
    if formula_rows:
        warnings.append("Formula-based values in row(s) " + ", ".join(str(n) for n in formula_rows) +
                        "; saved (cached) values were used where available. Verify these rows.")
    column_labels = {role: (first_cells[idx] if header_row is not None and idx < len(first_cells) and first_cells[idx]
                            else f"Column {idx + 1}") for role, idx in columns.items()}
    width = max((len(cells) for _, cells, _, _ in grid.rows), default=0)
    headers = tuple(first_cells[i] if header_row is not None and i < len(first_cells) and first_cells[i]
                    else f"Column {i + 1}" for i in range(width))
    return ImportResult(filename, file_format, grid.sheet, grid.sheets, column_labels,
                        mapping_source, needs_confirmation, tuple(rows), tuple(excluded), tuple(warnings),
                        headers=headers)


# ---------------------------------------------------------------------------
# PDF (text-based only; OCR is intentionally not implemented)
# ---------------------------------------------------------------------------

_PDF_REF = re.compile(r"\b(?=[A-Za-z0-9-]*\d)[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b")
_PDF_QTY_PATTERNS = (
    re.compile(r"(?i)\bqty[:\s]*(\d+)\b"),
    re.compile(r"(?i)\bquantity[:\s]*(\d+)\b"),
    re.compile(r"\bx\s*(\d+)\b"),
    re.compile(r"(\d+)\s*[x\u00d7]\b"),
    re.compile(r"(\d+)\s*(?:units?|pcs|pieces)\b", re.IGNORECASE),
    re.compile(r"\s(\d+)\s*$"),
)
_PDF_HEADING = re.compile(r"(?i)^\s*(purchase|sales|quotation|order|invoice)\s+(request|order|form|number|no\.?|ref|reference)\b")
_PDF_TOTALS = re.compile(r"(?i)^(sub\s*)?total\b|^grand\s+total\b")


def _pdf_quantity(text, ref_end=None):
    if ref_end is not None:
        # The number immediately after a reference is that item's quantity;
        # it wins over any other numbers later in the line.
        adjacent = re.match(r"[\s,;:]*?(\d+)\b", text[ref_end:])
        if adjacent:
            return int(adjacent.group(1))
    for pattern in _PDF_QTY_PATTERNS:
        match = pattern.search(text)
        if match:
            return int(match.group(1))
    return None


def _read_pdf(filename, data):
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError:
        raise IngestError("PDF support is unavailable in this installation.")
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception:
        raise IngestError("The PDF could not be read. It may be corrupted; re-export it and try again.")
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            raise IngestError("The PDF is password-protected. Remove the password and upload it again.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise IngestError(f"The PDF has more than {MAX_PDF_PAGES} pages. Split it and upload in parts.")
    rows, excluded, warnings = [], [], []
    counter = 0
    pages_without_text = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        lines = [line.strip() for line in text.splitlines()]
        if not any(lines):
            pages_without_text.append(page_number)
        for line_index, line in enumerate(lines, start=1):
            if not line:
                continue
            counter += 1
            source_id = f"P{page_number}L{line_index}"
            normalised = _norm_header(line)
            if "reference" in normalised and "quantity" in normalised:
                excluded.append(ExcludedRow(source_id, counter, "Repeated header row", (line,), page=page_number))
                continue
            if _PDF_TOTALS.match(line):
                excluded.append(ExcludedRow(source_id, counter, "Subtotal/total row (not a product line)", (line,), page=page_number))
                continue
            if _PDF_HEADING.match(line):
                excluded.append(ExcludedRow(source_id, counter, "Document heading (not a product line)", (line,), page=page_number))
                continue
            ref_match = _PDF_REF.search(line)
            quantity = _pdf_quantity(line, ref_match.end() if ref_match else None)
            if ref_match:
                rows.append(SourceRow(source_id, counter, ref_match.group(0), quantity,
                                      str(quantity) if quantity is not None else None,
                                      line, (line,), page=page_number))
            elif quantity is not None and len(line.split()) >= 3:
                # Product wording with a quantity but no recognisable reference:
                # kept for interpretation, never dropped.
                rows.append(SourceRow(source_id, counter, None, None, None, line, (line,), page=page_number))
            else:
                excluded.append(ExcludedRow(source_id, counter,
                                            "Unrecognised line (page text, not a product line)", (line,), page=page_number))
    if not rows and not excluded:
        raise IngestError("No text could be extracted from the PDF. Scanned or image-based PDFs are not "
                          "supported in this version (no OCR); upload the original spreadsheet or text instead.")
    if pages_without_text:
        warnings.append("No text was found on page(s) " + ", ".join(str(p) for p in pages_without_text) +
                        "; anything on those pages could not be read and is not included.")
    if len(rows) > MAX_PRODUCT_ROWS:
        raise IngestError("The PDF contains more product lines than one quotation allows (200). Split it and upload in parts.")
    warnings.append("Text was extracted from the PDF; extraction depends on the document layout. "
                    "Staff must confirm every item and quantity against the original before analysing.")
    return ImportResult(filename, "pdf", None, (), {}, "detected", True,
                        tuple(rows), tuple(excluded), tuple(warnings))


# ---------------------------------------------------------------------------
# JSON (documented structure, validated with Pydantic)
# ---------------------------------------------------------------------------

def _read_json(filename, data):
    from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

    class JsonItem(BaseModel):
        model_config = ConfigDict(extra="forbid")
        id: str | None = None
        reference: str | None = None
        description: str | None = None
        quantity: int

        @field_validator("quantity", mode="before")
        @classmethod
        def _quantity_must_be_a_positive_whole_number(cls, value):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("quantity must be a whole number")
            if value < 1:
                raise ValueError("quantity must be at least 1")
            return value

        @field_validator("id", "reference", "description", mode="before")
        @classmethod
        def _blank_strings_become_none(cls, value):
            if isinstance(value, str):
                return value.strip() or None
            return value

        @model_validator(mode="after")
        def _needs_reference_or_description(self):
            if not self.reference and not self.description:
                raise ValueError("each item needs a reference or a description")
            return self

    class JsonDocument(BaseModel):
        model_config = ConfigDict(extra="forbid")
        items: list[JsonItem] = Field(min_length=1, max_length=MAX_PRODUCT_ROWS)

    try:
        parsed = _json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, _json.JSONDecodeError):
        raise IngestError("The file is not valid JSON. Check the structure against the downloadable template.")
    if isinstance(parsed, list):
        parsed = {"items": parsed}
    try:
        document = JsonDocument.model_validate(parsed)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "document"
        raise IngestError(f"The JSON does not match the expected structure ({location}: {first['msg']}). "
                          "Check it against the downloadable template.")
    seen_ids = set()
    rows = []
    for index, item in enumerate(document.items, start=1):
        source_id = item.id or f"R{index}"
        if source_id in seen_ids:
            raise IngestError(f"The JSON contains a duplicate item id ('{source_id}'). Ids must be unique so every item can be reconciled.")
        seen_ids.add(source_id)
        cells = tuple(part for part in (item.reference or "", str(item.quantity), item.description or "") if part)
        rows.append(SourceRow(source_id, index, item.reference, item.quantity, str(item.quantity),
                              item.description or "", cells))
    return ImportResult(filename, "json", None, (),
                        {"reference": "reference", "quantity": "quantity", "description": "description"},
                        "detected", False,
                        tuple(rows), (), ())
