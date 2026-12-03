"""Local deterministic CLI; request JSON is structured input, not an AI extraction."""
import argparse
import json
import sys
from pathlib import Path

from .catalogue import Catalogue, import_catalogue
from .quotation import DemoPolicy, calculate_draft
from .schemas import CustomerRequest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("import-catalogue")
    create.add_argument("--csv", default="data/catalogue.csv")
    create.add_argument("--db", default="catalogue.sqlite3")
    quote = sub.add_parser("draft")
    quote.add_argument("request", help="JSON CustomerRequest with evidence and source per line")
    quote.add_argument("--db", default="catalogue.sqlite3")
    quote.add_argument("--policy", default="data/demo_policy.json")
    agent = sub.add_parser("agent", help="Gemini plain-text enquiry (stdin or --text)")
    agent.add_argument("--text")
    agent.add_argument("--db", default="catalogue.sqlite3")
    agent.add_argument("--policy", default="data/demo_policy.json")
    args = parser.parse_args()
    if args.command == "agent":
        from .agent import run_agent
        catalogue = Catalogue(args.db)
        try:
            result = run_agent(args.text if args.text is not None else sys.stdin.read(20001), catalogue, DemoPolicy(args.policy))
            print(json.dumps(result, indent=2))
        finally:
            catalogue.close()
        raise SystemExit(0 if result["status"] == "success" else 1)
    if args.command == "import-catalogue":
        print(f"Imported {import_catalogue(args.csv, args.db)} products")
    else:
        request = CustomerRequest.model_validate_json(Path(args.request).read_text())
        catalogue = Catalogue(args.db)
        try:
            print(calculate_draft(catalogue, DemoPolicy(args.policy), request).model_dump_json(indent=2))
        finally:
            catalogue.close()


if __name__ == "__main__":
    main()
