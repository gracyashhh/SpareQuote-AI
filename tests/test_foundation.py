import csv
import json
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from sparequote.catalogue import import_catalogue, read_products
from sparequote.quotation import DemoPolicy, calculate_draft, calculate_vat
from sparequote.schemas import CustomerRequest, RequestLine
from sparequote.tools import check_combined_stock, check_stock, match_request, search_catalogue, validate_quantity, verify_compatibility

ROOT = Path(__file__).resolve().parents[1]


def request_line(**kwargs):
    return RequestLine(evidence="untrusted customer evidence", source="manual:1", **kwargs)


def test_catalogue_integrity(catalogue):
    products = catalogue.all_products()
    assert len(products) == 36
    assert len({p.category for p in products}) == 10
    assert all(isinstance(p.unit_price_ex_vat_gbp, Decimal) for p in products)
    for p in products:
        assert catalogue.lookup_reference(p.sku)[0] == p
        assert catalogue.lookup_reference(p.manufacturer_ref)[0] == p
        if p.replacement_sku:
            assert catalogue.lookup_reference(p.replacement_sku)[0].status == "active"
    with pytest.raises(sqlite3.OperationalError):
        catalogue.connection.execute("DELETE FROM products")


def test_alias_and_sql_injection(catalogue):
    assert catalogue.resolve_legacy_reference(" av-old35 ").sku == "DEMO-TC01"
    assert catalogue.resolve_legacy_reference("AV-C35-A") is None
    assert catalogue.lookup_reference("' OR 1=1 --")[0] is None
    assert len(catalogue.all_products()) == 36


@pytest.mark.parametrize("value", [None, 0, -1, 1.5, True, False, "2.5", "2.0", "NaN", "", "two", "1e3"])
def test_invalid_quantities(value):
    with pytest.raises(ValueError):
        validate_quantity(value)


@pytest.mark.parametrize("value", [1, 20, "3", " 4 "])
def test_valid_quantities(value):
    assert validate_quantity(value) == int(value)


@pytest.mark.parametrize("value", [True, False, 2.5, 2.0, "2.0", "2.5", "1e3"])
def test_schema_does_not_coerce_invalid_quantity(catalogue, policy, value):
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=[request_line(reference="AV-C35-A", quantity=value)]))
    assert draft.lines[0].status == "invalid_qty"


def test_unknown_spec_is_not_verified(catalogue):
    req = request_line(reference="AV-C35-A", quantity=1, specifications={"material": "brass"})
    assert match_request(catalogue, req).status == "clarify"
    product = catalogue.lookup_reference("AV-C35-A")[0].model_copy(update={"compatible_models": ()})
    assert verify_compatibility(product, request_line(model="AV-M100")) == ((), ("model",))


def test_vague_single_candidate_and_description_search(catalogue):
    req = request_line(category="tap_cartridge", specifications={"diameter": "28mm"})
    assert len(search_catalogue(catalogue, req)) == 1
    assert match_request(catalogue, req).status == "clarify"
    assert len(search_catalogue(catalogue, request_line(description="raised base"))) == 1


def test_unknown_reference_never_falls_back(catalogue):
    req = request_line(reference="AV-C35-NOTREAL", category="tap_cartridge", model="AV-M100")
    assert match_request(catalogue, req).status == "not_found"


def test_combined_alias_stock_and_special_order(catalogue):
    stock = check_combined_stock(catalogue, [("AV-OLD35", 30), ("DEMO-TC01", 21)])
    assert stock["DEMO-TC01"].requested == 51
    assert not stock["DEMO-TC01"].sufficient
    assert not check_stock(catalogue, "HB-SV34", 1).sufficient
    assert not check_stock(catalogue, "CL-F2-OLD", 1).sufficient
    with pytest.raises(ValueError):
        check_stock(catalogue, "unknown", 1)


def test_vat_rounding_once(policy):
    assert calculate_vat(Decimal("0.025"), policy).vat == Decimal("0.01")
    assert calculate_vat(Decimal("0.02") * 3, policy).vat == Decimal("0.01")
    for bad in [Decimal("NaN"), Decimal("Infinity"), Decimal("-1"), 1.0]:
        with pytest.raises(ValueError):
            calculate_vat(bad, policy)


def test_empty_request_not_eligible(catalogue, policy):
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=[]))
    assert draft.partial and not draft.eligible_for_staff_approval and draft.totals is None


def test_caller_cannot_supply_price_or_approval():
    for override in [{"price": "0.01"}, {"approved": True}, {"status": "ready"}, {"stock": 999}]:
        with pytest.raises(ValidationError):
            request_line(**override)


def test_policy_tampering_rejected(tmp_path):
    raw = json.loads((ROOT / "data/demo_policy.json").read_text())
    raw["vat_rate"] = "0.00"
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        DemoPolicy(path)


@pytest.mark.parametrize("change", ["duplicate", "replacement", "negative_stock", "negative_price", "bad_status", "duplicate_spec", "empty"])
def test_bad_import_is_rejected_atomically(tmp_path, change):
    with (ROOT / "data/catalogue.csv").open(newline="") as stream:
        reader = csv.DictReader(stream)
        fields, rows = reader.fieldnames, list(reader)
    if change == "duplicate":
        rows[1]["legacy_refs"] = rows[0]["manufacturer_ref"]
    elif change == "replacement":
        rows[0]["replacement_sku"] = "unknown"
    elif change == "negative_stock":
        rows[0]["stock_available"] = "-1"
    elif change == "negative_price":
        rows[0]["unit_price_ex_vat_gbp"] = "-1"
    elif change == "bad_status":
        rows[0]["status"] = "available"
    elif change == "duplicate_spec":
        rows[0]["specifications"] = "base=flat;base=raised"
    else:
        rows = []
    source = tmp_path / "bad.csv"
    with source.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    db = tmp_path / "bad.sqlite3"
    with pytest.raises(ValueError):
        import_catalogue(source, db)
    assert not db.exists()


def test_import_will_not_overwrite(tmp_path):
    db = tmp_path / "existing.sqlite3"
    db.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        import_catalogue(ROOT / "data/catalogue.csv", db)
    assert db.read_bytes() == b"existing"


def test_runtime_does_not_read_gold():
    for path in (ROOT / "sparequote").glob("*.py"):
        assert "expected_results" not in path.read_text()
        assert "scenario_index" not in path.read_text()


def test_supplied_resources_present():
    for name in ["README.md", "CODEX_BRIEF.md", "data/catalogue.csv", "data/demo_policy.json", "qa/scenario_index.csv"]:
        assert (ROOT / name).is_file()
    expected = json.loads((ROOT / "qa/expected_results.json").read_text())
    assert len(expected) == 17
    for case in expected:
        assert (ROOT / case["input_file"]).stat().st_size > 0
        if case.get("alternate_input_file"):
            assert (ROOT / case["alternate_input_file"]).stat().st_size > 0


def test_unknown_requirements_do_not_become_compatibility(catalogue):
    req = request_line(category="tap_cartridge", brand="Merebrook", specifications={"diameter": "28mm", "material": "brass"})
    assert match_request(catalogue, req).status == "clarify"


def test_different_skus_share_stock_via_aliases(catalogue, policy):
    req = CustomerRequest(lines=[
        request_line(reference="AV-OLD35", quantity=30, separate_demand_confirmed=True),
        request_line(reference="DEMO-TC01", quantity=21, separate_demand_confirmed=True),
    ])
    draft = calculate_draft(catalogue, policy, req)
    assert all(x.status == "stock_review" and x.stock.requested == 51 for x in draft.lines)
    assert draft.totals is None


def test_cli_draft(tmp_path):
    import subprocess
    import sys
    db = tmp_path / "demo.sqlite3"
    imported = subprocess.run([sys.executable, "-m", "sparequote", "import-catalogue", "--db", str(db)], cwd=ROOT, capture_output=True, text=True, check=True)
    assert "Imported 36 products" in imported.stdout
    result = subprocess.run([sys.executable, "-m", "sparequote", "draft", "examples/manual_request.json", "--db", str(db)], cwd=ROOT, capture_output=True, text=True, check=True)
    draft = json.loads(result.stdout)
    assert draft["totals"] == {"subtotal_ex_vat": "447.00", "vat": "89.40", "total_inc_vat": "536.40"}
    assert draft["approved"] is False and draft["export_allowed"] is False
