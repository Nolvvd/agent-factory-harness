"""Shared test setup: every test writes its database and evidence logs to a temp folder."""

import pytest


@pytest.fixture(autouse=True)
def isolated_files(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("HARNESS_LEDGER_DIR", str(tmp_path / "ledger"))
    monkeypatch.setenv("PRODUCTS_DIR", str(tmp_path / "products"))
    monkeypatch.delenv("PRODUCT_GIT_BASE", raising=False)
    monkeypatch.delenv("BOT_GITHUB_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HARNESS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.delenv("PUBLIC_URL", raising=False)
