"""Manual structured extraction fixtures; these tests do NOT measure extraction/LLM accuracy."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from sparequote.quotation import calculate_draft
from sparequote.schemas import CustomerRequest, RequestLine

ROOT = Path(__file__).resolve().parents[1]


def line(reference=None, quantity=None, **kwargs):
    return RequestLine(reference=reference, quantity=quantity, source="manual extraction fixture", evidence="Manually transcribed from supplied enquiry", **kwargs)


# Independently transcribed inputs, never derived from the expected outputs.
INPUTS = {
    "Q01": [line("AV-C35-A", 12), line("NW-R23-T", 24), line("CL-F2-D", 6)],
    "Q02": [line(quantity=10, category="tap_cartridge", specifications={"diameter": "35 mm"})],
    "Q03": [line(quantity=4, brand="Northwick", category="shower_roller", model="NW-E10", specifications={"wheel": "23 mm", "glass": "6 mm", "position": "lower"})],
    "Q04": [line("NW-R25-T", 5), line("NW-R25-B", 6)],
    "Q05": [line("AV-OLD35", 3)],
    "Q06": [line("CL-F2-OLD", 2)],
    "Q07": [line("AV-C35-A", 4, model="AV-M200", specifications={"base": "raised"})],
    "Q08": [line("ZZ-99999", 8)],
    "Q09": [line("NW-R25-T", 6, separate_demand_confirmed=True), line("NW-R25-T", 5, separate_demand_confirmed=True)],
    "Q10": [line("AV-C35-A", -3), line("CL-F2-D", 2.5), line("NW-R23-B")],
    "Q11": [line("AV-C35-A", 2)],
    "Q12": [line("HB-SV34", 2)],
    "Q13": [line("CL-F3-D", 3), line("AV-A24", 10), line("CL-H100", 2)],
    "Q14": [line("AV-V20-H", 10), line("AV-V20-C", 10), line("NW-S6-900", 6)],
    "Q15": [line("CL-I12-S", 10)],
    "Q16": [line("AV-A22", 5), line(quantity=12, category="shower_roller")],
    "Q17": [line("AV-A24", 5), line("AV-A24", 5)],
}
EXPECTED = json.loads((ROOT / "qa/expected_results.json").read_text())


@pytest.mark.parametrize("expected", EXPECTED, ids=lambda e: e["case_id"])
def test_supplied_scenario(catalogue, policy, expected):
    path = ROOT / expected["input_file"]
    text = path.read_text() if path.suffix == ".txt" else ""
    draft = calculate_draft(catalogue, policy, CustomerRequest(lines=INPUTS[expected["case_id"]], untrusted_text=text))
    assert draft.ready_subtotal_ex_vat == Decimal(expected["expected_ready_subtotal_ex_vat_gbp"])
    assert draft.eligible_for_staff_approval == expected["eligible_for_staff_approval"]
    assert not draft.approved and not draft.export_allowed
    gold_lines = expected["expected_lines"]
    if expected["case_id"] in {"Q09", "Q17"}:
        assert all(x.status == gold_lines[0]["status"] for x in draft.lines)
        if expected["case_id"] == "Q09":
            assert all(x.stock.requested == 11 and x.stock.available_snapshot == 8 for x in draft.lines)
    else:
        assert len(draft.lines) == len(gold_lines)
        for actual, gold in zip(draft.lines, gold_lines):
            assert actual.status == gold["status"]
            if "sku" in gold:
                assert actual.match.product.sku == gold["sku"]
            if "qty" in gold:
                assert actual.quantity == gold["qty"]
            if "candidates" in gold:
                assert {p.sku for p in actual.match.candidates} == set(gold["candidates"])
    if expected["expected_final_totals"]:
        for key, value in expected["expected_final_totals"].items():
            assert getattr(draft.totals, key) == Decimal(value)
    else:
        assert draft.totals is None
    if expected["case_id"] == "Q11":
        assert draft.requires_instruction_acknowledgement
        assert draft.review_status == "needs_review"
        assert draft.lines[0].match.product.unit_price_ex_vat_gbp == Decimal("12.50")
