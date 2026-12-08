"""The database URL must open with the drivers the image actually ships.

Production's DATABASE_URL names ``postgresql+psycopg`` (psycopg 3). The image
only installed psycopg2, so every deploy crashed on import with
``No module named 'psycopg'`` and the host silently kept serving an old build
— including one with an open security hole. The suite never noticed because
it runs on SQLite.
"""
from pathlib import Path

from app.core import database as d

REQS = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()


def _only(monkeypatch, *installed):
    monkeypatch.setattr(d, "_importable", lambda m: m in installed)


def test_both_postgres_drivers_are_required():
    assert "psycopg[binary]" in REQS
    assert "psycopg2-binary" in REQS


def test_missing_psycopg3_falls_back_to_psycopg2(monkeypatch):
    _only(monkeypatch, "psycopg2")
    assert d.resolve_database_url("postgresql+psycopg://u:p@h:5432/db") == "postgresql+psycopg2://u:p@h:5432/db"


def test_missing_psycopg2_falls_back_to_psycopg3(monkeypatch):
    _only(monkeypatch, "psycopg")
    assert d.resolve_database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


def test_installed_driver_is_left_alone(monkeypatch):
    _only(monkeypatch, "psycopg", "psycopg2")
    assert d.resolve_database_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


def test_postgres_scheme_is_accepted(monkeypatch):
    _only(monkeypatch, "psycopg2")
    assert d.resolve_database_url(" postgres://u:p@h/db ") == "postgresql://u:p@h/db"


def test_sqlite_and_other_drivers_untouched(monkeypatch):
    _only(monkeypatch)
    assert d.resolve_database_url("sqlite:///./x.db") == "sqlite:///./x.db"
    assert d.resolve_database_url("postgresql+asyncpg://h/db") == "postgresql+asyncpg://h/db"
