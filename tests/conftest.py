from pathlib import Path

import pytest

from sparequote.catalogue import Catalogue, import_catalogue
from sparequote.quotation import DemoPolicy

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def catalogue(tmp_path):
    db = tmp_path / "catalogue.sqlite3"
    import_catalogue(ROOT / "data/catalogue.csv", db)
    catalogue = Catalogue(db)
    yield catalogue
    catalogue.close()


@pytest.fixture
def policy():
    return DemoPolicy(ROOT / "data/demo_policy.json")
