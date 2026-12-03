"""Import trusted synthetic CSV once; runtime catalogue access is read-only."""
import csv
import json
import sqlite3
from pathlib import Path

from .schemas import Product


def norm(value: str) -> str:
    return "".join(value.casefold().split())


def read_products(path: str | Path) -> list[Product]:
    products = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if set(reader.fieldnames or []) != set(Product.model_fields):
            raise ValueError("Unexpected catalogue columns")
        for row in reader:
            specs = {}
            for pair in filter(None, row["specifications"].split(";")):
                key, value = pair.split("=", 1)
                if not key.strip() or not value.strip() or norm(key) in specs:
                    raise ValueError("Invalid or duplicate specification")
                specs[norm(key)] = value.strip()
            row.update(
                specifications=specs,
                legacy_refs=tuple(filter(None, row["legacy_refs"].split(";"))),
                compatible_models=tuple(filter(None, row["compatible_models"].split(";"))),
                stock_available=int(row["stock_available"]),
                indicative_lead_days=int(row["indicative_lead_days"]) if row["indicative_lead_days"] else None,
                replacement_sku=row["replacement_sku"] or None,
            )
            products.append(Product(**row))
    if not products:
        raise ValueError("Empty catalogue")
    refs = set()
    skus = {p.sku for p in products}
    for p in products:
        for ref in (p.sku, p.manufacturer_ref, *p.legacy_refs):
            if not norm(ref) or norm(ref) in refs:
                raise ValueError(f"Duplicate or blank reference: {ref}")
            refs.add(norm(ref))
        if p.replacement_sku and (p.replacement_sku not in skus or p.replacement_sku == p.sku):
            raise ValueError("Invalid replacement link")
    return products


def import_catalogue(csv_path: str | Path, db_path: str | Path) -> int:
    products = read_products(csv_path)
    path = Path(db_path)
    # Exclusive creation prevents accidental overwrite of an existing snapshot.
    with path.open("xb"):
        pass
    try:
        with sqlite3.connect(path) as conn:
            conn.executescript("CREATE TABLE products (sku TEXT PRIMARY KEY, payload TEXT NOT NULL);"
                               "CREATE TABLE refs (reference TEXT PRIMARY KEY, sku TEXT NOT NULL, kind TEXT NOT NULL);")
            for p in products:
                conn.execute("INSERT INTO products VALUES (?, ?)", (p.sku, p.model_dump_json()))
                for ref, kind in [(p.sku, "exact"), (p.manufacturer_ref, "exact"), *[(r, "legacy") for r in p.legacy_refs]]:
                    conn.execute("INSERT INTO refs VALUES (?, ?, ?)", (norm(ref), p.sku, kind))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return len(products)


class Catalogue:
    def __init__(self, path: str | Path):
        self.connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        self.connection.execute("PRAGMA query_only=ON")

    def close(self):
        self.connection.close()

    def lookup_reference(self, reference: str) -> tuple[Product | None, str]:
        row = self.connection.execute(
            "SELECT p.payload, r.kind FROM refs r JOIN products p ON p.sku=r.sku WHERE r.reference=?",
            (norm(reference),),
        ).fetchone()
        return (Product.model_validate_json(row[0]), row[1]) if row else (None, "unresolved")

    def resolve_legacy_reference(self, reference: str) -> Product | None:
        product, kind = self.lookup_reference(reference)
        return product if kind == "legacy" else None

    def all_products(self) -> tuple[Product, ...]:
        return tuple(Product.model_validate_json(row[0]) for row in self.connection.execute("SELECT payload FROM products ORDER BY sku"))
