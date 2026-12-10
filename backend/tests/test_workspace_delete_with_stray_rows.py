"""Deleting a workspace must not be blocked by rows missing its org_id.

Production log, every minute for days:

    ForeignKeyViolation: delete on table "users" violates foreign key
    constraint "agent_runs_user_id_fkey" ... swept 0 of 5 expired demo workspace(s)

An ``agent_runs`` row with a NULL org_id pointed at a demo user. Deletion goes
by org_id, so it skipped that row, then could not delete the user — and the
expired demo data was never removed. Foreign keys are switched ON here because
SQLite ignores them otherwise and this test would prove nothing.
"""
import uuid

import pytest
from sqlalchemy import event, select

from app.core.database import SessionLocal, engine, init_db
from app.core.security import hash_password
from app.models import AgentRun, Conversation, Message, Organization, Task, User
from app.services import tenancy


@pytest.fixture
def strict_foreign_keys():
    def _on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    event.listen(engine, "connect", _on)
    engine.dispose()
    init_db()
    try:
        yield
    finally:
        event.remove(engine, "connect", _on)
        engine.dispose()


def test_rows_without_the_org_stamp_do_not_block_deletion(strict_foreign_keys):
    db = SessionLocal()
    try:
        doomed = tenancy.create_org(db, f"doomed-{uuid.uuid4().hex[:6]}")
        keeper = tenancy.create_org(db, f"keeper-{uuid.uuid4().hex[:6]}")
        u = User(email=f"d-{uuid.uuid4().hex[:6]}@example.com", full_name="Doomed",
                 hashed_password=hash_password("x"), role="admin", org_id=doomed.id)
        k = User(email=f"k-{uuid.uuid4().hex[:6]}@example.com", full_name="Keeper",
                 hashed_password=hash_password("x"), role="admin", org_id=keeper.id)
        db.add_all([u, k])
        db.flush()
        # Strays: written with no tenant context, so org_id stayed NULL.
        db.add(AgentRun(agent="document", user_id=u.id, org_id=None))
        conv = Conversation(user_id=u.id, title="stray", org_id=None)
        db.add(conv)
        db.flush()
        db.add(Message(conversation_id=conv.id, role="user", content="hi", org_id=None))
        # Another workspace's task assigned to the doomed user: keep the task,
        # drop the assignment.
        db.add(Task(title="keep me", owner_id=k.id, assignee_id=u.id, org_id=keeper.id))
        db.commit()
        doomed_id, keeper_id, user_id = doomed.id, keeper.id, u.id

        tenancy.delete_org(db, db.get(Organization, doomed_id))

        assert db.get(Organization, doomed_id) is None
        assert db.scalar(select(User).where(User.id == user_id)) is None
        assert db.scalar(select(AgentRun).where(AgentRun.user_id == user_id)) is None
        task = db.scalar(select(Task).where(Task.org_id == keeper_id))
        assert task is not None and task.assignee_id is None
        assert db.get(Organization, keeper_id) is not None
    finally:
        db.close()
