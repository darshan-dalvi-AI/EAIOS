"""Append-only audit trail.

Includes the granular PII flag: whenever an agent (or a graph API query)
accesses sensitive, personally identifiable entities in the Knowledge Graph
— people, emails, phone numbers — a ``pii.access`` entry is written and a
``security.pii`` event is pushed to the realtime feed so admins see it live.
"""
import json

from sqlalchemy.orm import Session

from app.models import AuditLog


def log(db: Session, action: str, user_id: str | None = None, detail: str = "", ip: str = "") -> None:
    # Resolve the address now rather than at read time: the account may be gone
    # by the time anyone reads this row, and "who" is the whole point of it.
    # db.get hits the identity map, so within a request this is not a query.
    email = ""
    if user_id:
        from app.models import User

        actor = db.get(User, user_id)
        email = actor.email if actor else ""
    db.add(AuditLog(user_id=user_id, actor_email=email, action=action, detail=detail[:2000], ip=ip))
    db.commit()


def flag_pii(db: Session, user_id: str | None, source: str, entities: list[str], ip: str = "") -> None:
    """Granular privacy flag — records WHO accessed WHICH sensitive entities
    through WHAT path (e.g. 'document_agent.graph', 'graph.relate')."""
    if not entities:
        return
    detail = json.dumps({"source": source, "entities": entities[:10]})
    log(db, "pii.access", user_id, detail, ip)
    try:
        from app.core.events import hub

        from app.models import User

        who = db.get(User, user_id) if user_id else None
        hub.publish("security.pii", org_id=who.org_id if who else None, only_user=user_id,
                    source=source, entities=entities[:5], user_id=user_id)
    except Exception:  # noqa: BLE001 — the audit row is the contract; the event is best-effort
        pass
