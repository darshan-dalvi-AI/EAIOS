"""Production must not run on a database the next deploy will delete.

A service was moved to a new name and its DATABASE_URL was never copied over.
The app fell back to its default — a SQLite file inside the container — and
worked perfectly, because an empty database is a valid database. Every deploy
then rebuilt the container and wiped it. The first sign was users finding that
their accounts no longer existed.
"""
from app.core.config import Settings, verify_production_secrets

GOOD_SECRET = "k" * 48


def test_production_on_the_default_sqlite_refuses_to_start():
    problems = verify_production_secrets(Settings(ENVIRONMENT="production", SECRET_KEY=GOOD_SECRET))
    assert any("SQLite" in p for p in problems)


def test_production_on_postgres_is_fine():
    s = Settings(ENVIRONMENT="production", SECRET_KEY=GOOD_SECRET,
                 DATABASE_URL="postgresql://u:p@db.example:5432/kos")
    assert verify_production_secrets(s) == []


def test_a_persistent_disk_can_opt_in_explicitly():
    s = Settings(ENVIRONMENT="production", SECRET_KEY=GOOD_SECRET, ALLOW_SQLITE_IN_PRODUCTION=True)
    assert verify_production_secrets(s) == []


def test_development_on_sqlite_is_unaffected():
    assert verify_production_secrets(Settings(ENVIRONMENT="development")) == []
