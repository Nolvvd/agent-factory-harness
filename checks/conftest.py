"""Examiner setup. Each check gets its own temp database; PLANTED_BUG=<name> plants one bug."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))          # makes `planted_bugs` importable


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "check.db"))
    monkeypatch.setenv("HARNESS_LEDGER_DIR", str(tmp_path / "ledger"))
    monkeypatch.setenv("PRODUCTS_DIR", str(tmp_path / "products"))
    monkeypatch.setenv("HARNESS_LOG_DIR", str(tmp_path / "logs"))
    for var in ("PRODUCT_GIT_BASE", "BOT_GITHUB_TOKEN", "PUBLIC_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    bug = os.environ.get("PLANTED_BUG")
    if bug:
        import planted_bugs
        planted_bugs.apply(bug, monkeypatch)
