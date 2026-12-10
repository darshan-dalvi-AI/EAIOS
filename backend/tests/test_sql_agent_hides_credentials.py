"""The SQL agent answers any signed-in member, so it must never hand out
credential material — not even the caller's own workspace's.

Before this, ``SELECT email, hashed_password FROM users`` from an ordinary
employee returned every colleague's password hash, ready for offline cracking.
"""
import secrets

from app.agents.sql_agent import SQLAgent, schema_description
from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models import User
from app.services import tenancy


def _agent():
    init_db()
    db = SessionLocal()
    org = tenancy.create_org(db, f"cred-{secrets.token_hex(3)}")
    db.info["org_id"] = org.id
    u = User(email=f"e-{secrets.token_hex(4)}@example.com", full_name="Emp",
             hashed_password=hash_password("secret-pass-1"), role="employee", org_id=org.id)
    db.add(u)
    db.commit()
    return SQLAgent(db, u), db


def test_asking_for_password_hashes_is_refused():
    agent, db = _agent()
    try:
        for sql in ("SELECT email, hashed_password FROM users",
                    "SELECT verify_code_hash FROM users",
                    'SELECT "hashed_password" FROM users'):
            assert agent._validate(sql), sql
    finally:
        db.close()


def test_select_star_from_users_carries_no_secret_columns():
    agent, db = _agent()
    try:
        scoped, params = agent._tenant_scope("SELECT * FROM users")
        cols, rows = agent._run_query(scoped, params)
        assert "email" in cols
        assert not {"hashed_password", "verify_code_hash", "token_epoch"} & set(cols)
    finally:
        db.close()


def test_reset_codes_table_is_unreachable_and_unadvertised():
    agent, db = _agent()
    try:
        import pytest

        from app.agents.sql_agent import _GuardReject
        with pytest.raises(_GuardReject):
            agent._tenant_scope("SELECT * FROM password_resets")
        schema = schema_description()
        assert "password_resets" not in schema
        assert "hashed_password" not in schema
    finally:
        db.close()
