"""Broken variants of the harness, applied in-process by checks/conftest.py when
PLANTED_BUG=<name> is set. Each replaces ONE guard with a version that does not guard."""

from importlib import import_module

NAMES = ("no_cap", "no_approval", "no_dedupe")


def apply(name: str, monkeypatch) -> None:
    import_module(f"planted_bugs.{name}").apply(monkeypatch)
