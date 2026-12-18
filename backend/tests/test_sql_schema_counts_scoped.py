"""SQL Studio's table list must count only the caller's workspace.

Found on the live site: a brand-new demo workspace's SQL Studio listed
"organizations 19, documents 138, users 64, conversations 35" - the totals of
every company on the server. The counts were raw COUNT(*) queries, which the
ORM tenant filter cannot see. They now go through the SQL agent's guard.
"""
from fastapi.testclient import TestClient

from _feature_helpers import signup, upload
from app.main import app


def _rows(c, h):
    r = c.get("/api/agents/sql/schema", headers=h)
    assert r.status_code == 200, r.text
    return {t["table"]: t for t in r.json()}


def test_counts_are_this_workspace_only_and_registry_is_hidden():
    with TestClient(app) as c:
        _, ha, _ = signup(c)
        for i in range(3):
            upload(c, ha, name=f"a{i}.txt")
        _, hb, _ = signup(c)
        upload(c, hb, name="b.txt")

        b = _rows(c, hb)
        assert b["documents"]["rows"] == 1
        assert b["users"]["rows"] == 1
        assert "organizations" not in b and "password_resets" not in b and "notes" not in b
        assert "hashed_password" not in b["users"]["columns"]
        assert _rows(c, ha)["documents"]["rows"] == 3
