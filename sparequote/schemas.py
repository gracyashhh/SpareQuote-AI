from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Status(StrEnum):
    READY = "ready"
    CLARIFY = "clarify"
    STOCK = "stock_review"
    REPLACEMENT = "replacement_review"
    CONFLICT = "conflict"
    NOT_FOUND = "not_found"
    INVALID_QTY = "invalid_qty"


class Product(Schema):
    sku: str
    manufacturer_ref: str
    legacy_refs: tuple[str, ...] = ()
    brand: str
    category: str
    name: str
    compatible_models: tuple[str, ...] = ()
    specifications: dict[str, str]
    unit_price_ex_vat_gbp: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    stock_available: int = Field(ge=0, strict=True)
    status: Literal["active", "discontinued", "special_order"]
    indicative_lead_days: int | None = Field(default=None, ge=0, strict=True)
    replacement_sku: str | None = None

    @field_validator("sku", "manufacturer_ref", "brand", "category", "name")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Required catalogue field is blank")
        return value.strip()


class RequestLine(Schema):
    evidence: str = Field(max_length=10000)
    source: str = Field(min_length=1, max_length=500)
    quantity: StrictInt | StrictStr | None = None
    reference: str | None = None
    description: str = ""
    category: str | None = None
    brand: str | None = None
    model: str | None = None
    specifications: dict[str, str] = Field(default_factory=dict)
    # Separate demands must be explicitly confirmed by a trusted caller/staff.
    separate_demand_confirmed: bool = False

    @field_validator("quantity", mode="before")
    @classmethod
    def preserve_quantity(cls, value):
        # Preserve fractional numeric values and booleans as invalid strings.
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, float):
            return str(value)
        return value


class CustomerRequest(Schema):
    lines: tuple[RequestLine, ...] = Field(max_length=200)
    untrusted_text: str = Field(default="", max_length=100000)
    discount_requested: bool = False
    suspicious_instructions: bool = False


class Clarification(Schema):
    question: str
    unresolved_fields: tuple[str, ...] = ()


class CatalogueMatch(Schema):
    product: Product | None = None
    candidates: tuple[Product, ...] = ()
    basis: Literal["exact", "legacy", "evidence", "unresolved"] = "unresolved"
    status: Status
    clarification: Clarification | None = None


class StockCheck(Schema):
    sku: str
    requested: int
    available_snapshot: int
    sufficient: bool
    warning: str = "Snapshot only; never reserved or guaranteed"


class QuotationLine(Schema):
    request: RequestLine
    match: CatalogueMatch
    status: Status
    quantity: int | None = None
    stock: StockCheck | None = None
    line_total_ex_vat: Decimal | None = None
    clarification: Clarification | None = None


class Totals(Schema):
    subtotal_ex_vat: Decimal
    vat: Decimal
    total_inc_vat: Decimal


class QuotationDraft(Schema):
    lines: tuple[QuotationLine, ...]
    ready_subtotal_ex_vat: Decimal
    partial: bool
    totals: Totals | None
    review_status: Literal["needs_review", "awaiting_staff_approval"]
    eligible_for_staff_approval: bool
    requires_instruction_acknowledgement: bool
    warnings: tuple[str, ...]
    approved: Literal[False] = False
    export_allowed: Literal[False] = False
