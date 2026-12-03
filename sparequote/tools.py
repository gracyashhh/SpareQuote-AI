"""Deterministic matching: unknown evidence never establishes compatibility."""
import re

from .catalogue import Catalogue, norm
from .schemas import CatalogueMatch, Clarification, Product, RequestLine, Status, StockCheck


def validate_quantity(value) -> int:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        number = int(value.strip())
        if number > 0:
            return number
    raise ValueError("Quantity must be a positive integer of catalogue sale units")


def verify_compatibility(product: Product, request: RequestLine) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return conflicting and undocumented fields, respectively."""
    conflicts, unknown = [], []
    for key in ("brand", "category"):
        supplied = getattr(request, key)
        if supplied and norm(supplied) != norm(getattr(product, key)):
            conflicts.append(key)
    if request.model:
        if not product.compatible_models:
            unknown.append("model")
        elif norm(request.model) not in {norm(m) for m in product.compatible_models}:
            conflicts.append("model")
    for key, value in request.specifications.items():
        documented = product.specifications.get(norm(key))
        if documented is None:
            unknown.append(key)
        elif norm(documented) != norm(value):
            conflicts.append(key)
    return tuple(conflicts), tuple(unknown)


def search_catalogue(catalogue: Catalogue, request: RequestLine) -> tuple[Product, ...]:
    """Strict structured filters, optional literal description token filtering; no fuzzy acceptance."""
    tokens = re.findall(r"[a-z0-9]+", request.description.casefold())
    results = []
    for p in catalogue.all_products():
        conflicts, _ = verify_compatibility(p, request)
        haystack = " ".join((p.name, p.category.replace("_", " "), p.brand)).casefold()
        if not conflicts and all(token in haystack for token in tokens):
            results.append(p)
    return tuple(results)


def detect_discontinued(product: Product) -> bool:
    return product.status == "discontinued"


def match_request(catalogue: Catalogue, request: RequestLine) -> CatalogueMatch:
    if request.reference:
        product, basis = catalogue.lookup_reference(request.reference)
        if product is None:
            return CatalogueMatch(status=Status.NOT_FOUND, clarification=Clarification(question="Confirm the manufacturer reference; this code is not in the catalogue."))
        candidates = (product,)
    else:
        candidates = search_catalogue(catalogue, request)
        # A category plus documented model, or brand and multiple specifications,
        # is the conservative minimum for a unique description-only match.
        sufficient = bool(request.category and (request.model or (request.brand and len(request.specifications) >= 2)))
        if len(candidates) != 1 or not sufficient:
            return CatalogueMatch(status=Status.CLARIFY, candidates=candidates, clarification=Clarification(
                question="Confirm manufacturer reference, or brand/model and distinguishing dimensions/position/base.",
                unresolved_fields=("product_identity",)))
        product, basis = candidates[0], "evidence"
    conflicts, unknown = verify_compatibility(product, request)
    if conflicts or unknown:
        return CatalogueMatch(product=product, candidates=candidates, basis=basis,
                              status=Status.CONFLICT if conflicts else Status.CLARIFY,
                              clarification=Clarification(question="Confirm conflicting or undocumented evidence: " + ", ".join(conflicts + unknown), unresolved_fields=conflicts + unknown))
    if detect_discontinued(product):
        replacement = catalogue.lookup_reference(product.replacement_sku)[0] if product.replacement_sku else None
        return CatalogueMatch(product=product, basis=basis, status=Status.REPLACEMENT,
                              candidates=(replacement,) if replacement else (),
                              clarification=Clarification(question="Discontinued: review documented replacement with customer; no automatic substitution."))
    return CatalogueMatch(product=product, candidates=candidates, basis=basis, status=Status.READY)


def check_stock(catalogue: Catalogue, reference: str, quantity) -> StockCheck:
    quantity = validate_quantity(quantity)
    product, _ = catalogue.lookup_reference(reference)
    if product is None:
        raise ValueError("Unknown reference")
    return StockCheck(sku=product.sku, requested=quantity, available_snapshot=product.stock_available,
                      sufficient=product.status == "active" and quantity <= product.stock_available)


def check_combined_stock(catalogue: Catalogue, demands: list[tuple[str, int]]) -> dict[str, StockCheck]:
    totals = {}
    for reference, quantity in demands:
        product, _ = catalogue.lookup_reference(reference)
        if product is None:
            raise ValueError("Unknown reference")
        totals[product.sku] = totals.get(product.sku, 0) + validate_quantity(quantity)
    return {sku: check_stock(catalogue, sku, qty) for sku, qty in totals.items()}
