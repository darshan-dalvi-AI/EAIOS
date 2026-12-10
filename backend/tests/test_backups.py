"""A backup is only a backup if it restores.

Round trip: snapshot the live test database, restore it into a brand-new empty
database, and compare row counts and a few values that are easy to mangle
(timestamps, binary blobs, booleans). Plus the guard rails: never restore over
real data, never include reset codes, owner-only endpoints.
"""
import gzip
import json
import os
import tempfile
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from app.core.config import settings
from app.core.database import engine
from app.main import app
from app.models import Organization, ProjectFile, User
from app.services import backup


def _signup(c, email):
    r = c.post("/api/auth/signup", json={"company_name": f"Bk {uuid.uuid4().hex[:6]}", "full_name": "Owner",
                                         "email": email, "password": "Initial-pass-123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']['access_token']}"}


def test_snapshot_restores_into_an_empty_database(monkeypatch):
    with TestClient(app) as c:
        _signup(c, f"bk-{uuid.uuid4().hex[:6]}@example.com")
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "snap.json.gz")
    counts = backup.write_snapshot(engine, path)
    assert counts["users"] >= 1 and counts["organizations"] >= 1
    assert "password_resets" not in counts

    with gzip.open(path, "rt") as f:
        doc = json.load(f)
    assert doc["format"] == "k-os-backup" and doc["version"] == 1

    target = create_engine(f"sqlite:///{os.path.join(tmpdir, 'restored.db')}")
    import app.core.database as dbmod
    monkeypatch.setattr(dbmod, "engine", target)
    restored = backup.restore(target, path)
    for table in ("users", "organizations", "documents"):
        assert restored.get(table, 0) == counts.get(table, 0), table

    with target.connect() as conn, engine.connect() as live:
        assert conn.scalar(select(func.count()).select_from(User.__table__)) == \
               live.scalar(select(func.count()).select_from(User.__table__))
        # timestamps and booleans survive as their real types
        u = conn.execute(select(User.__table__.c.created_at, User.__table__.c.is_active).limit(1)).first()
        assert u is not None and u[0] is not None and isinstance(u[1], bool)


def test_binary_columns_round_trip(monkeypatch):
    """project_files.ydoc is the collaborative editor's binary CRDT state."""
    file_id = uuid.uuid4().hex
    payload = bytes(range(256)) * 3
    with engine.begin() as conn:
        org_id = conn.execute(select(Organization.__table__.c.id).limit(1)).scalar()
        conn.execute(ProjectFile.__table__.insert().values(
            id=file_id, project_id=uuid.uuid4().hex, path="src/x.py", content="print(1)",
            ydoc=payload, org_id=org_id))
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "snap.json.gz")
    backup.write_snapshot(engine, path)
    target = create_engine(f"sqlite:///{os.path.join(tmpdir, 'restored.db')}")
    import app.core.database as dbmod
    monkeypatch.setattr(dbmod, "engine", target)
    backup.restore(target, path)
    with target.connect() as conn:
        got = conn.execute(select(ProjectFile.__table__.c.ydoc).where(ProjectFile.__table__.c.id == file_id)).scalar()
    assert got == payload


def test_restore_refuses_a_database_that_has_users(monkeypatch):
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "snap.json.gz")
    backup.write_snapshot(engine, path)
    with pytest.raises(RuntimeError):
        backup.restore(engine, path)


def test_run_backup_stores_and_prunes_locally(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "BACKUP_KEEP", 2)
    names = set()
    import time
    for _ in range(3):
        r = backup.run_backup()
        assert r["ok"], r
        names.add(r["name"])
        time.sleep(1.1)          # names are per-second
    kept = backup.list_backups()
    assert len(kept) == 2 and kept[0]["name"] == sorted(names)[-1]
    assert backup.status()["last_ok"] is True


def test_backup_endpoints_are_platform_owner_only(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    email = f"bkowner-{uuid.uuid4().hex[:6]}@example.com"
    with TestClient(app) as c:
        h = _signup(c, email)
        assert c.post("/api/admin/backups", headers=h).status_code == 403
        assert c.get("/api/admin/backups", headers=h).status_code == 403
        monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", email)
        r = c.post("/api/admin/backups", headers=h)
        assert r.status_code == 200, r.text
        name = r.json()["name"]
        listed = c.get("/api/admin/backups", headers=h).json()["backups"]
        assert listed[0]["name"] == name
        dl = c.get(f"/api/admin/backups/{name}", headers=h)
        assert dl.status_code == 200 and dl.content[:2] == b"\x1f\x8b"     # gzip magic
        assert c.get("/api/admin/backups/..%2Fetc.json.gz", headers=h).status_code in (400, 404)
