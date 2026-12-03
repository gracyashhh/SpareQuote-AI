"""Explicit opt-in: Q01/Q02/Q04 only; resume recorded runs; stop on provider failure."""
import json
from pathlib import Path

from sparequote.agent import run_agent
from sparequote.catalogue import Catalogue
from sparequote.quotation import DemoPolicy


def main():
    catalogue = Catalogue("catalogue.sqlite3")
    policy = DemoPolicy("data/demo_policy.json")
    gold = {x["case_id"]: x for x in json.loads(Path("qa/expected_results.json").read_text())}
    output = Path("verification/live_gemini.json")
    reports = json.loads(output.read_text()) if output.exists() else []
    try:
        for case in ("Q01", "Q02", "Q04"):
            if any(r["case"] == case for r in reports):
                continue
            expected = gold[case]
            result = run_agent(Path(expected["input_file"]).read_text(), catalogue, policy)
            if result["status"] == "success":
                draft = result["draft"]
                checks = {
                    "statuses": [x["status"] for x in draft["lines"]] == [x["status"] for x in expected["expected_lines"]],
                    "subtotal": draft["ready_subtotal_ex_vat"] == expected["expected_ready_subtotal_ex_vat_gbp"],
                    "totals": draft["totals"] == expected["expected_final_totals"],
                    "products_and_quantities": all(
                        actual["quantity"] == wanted.get("qty") and
                        (actual["match"]["product"]["sku"] if actual["match"]["product"] else None) == wanted.get("sku")
                        for actual, wanted in zip(draft["lines"], expected["expected_lines"])
                    ) and len(draft["lines"]) == len(expected["expected_lines"]),
                    "candidates": all(
                        "candidates" not in wanted or {p["sku"] for p in actual["match"]["candidates"]} == set(wanted["candidates"])
                        for actual, wanted in zip(draft["lines"], expected["expected_lines"])
                    ),
                    "human_approval": not draft["approved"] and not draft["export_allowed"],
                }
            else:
                checks = {}
            reports.append({"case": case, "checks": checks, "result": result})
            print(case, result["status"], checks or result["error"], flush=True)
            if result["error"] in {"api_or_network_failure", "rate_limit_or_quota", "credentials_rejected", "credentials_or_permission_denied", "model_unavailable", "invalid_api_request"} or (result["error"] or "").startswith("missing_credentials"):
                break
    finally:
        catalogue.close()
    Path("verification/live_gemini.json").write_text(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
