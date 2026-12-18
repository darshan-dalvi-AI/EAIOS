import json
import os

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agents import registry
from app.agents.sql_agent import SQLAgent
from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.core.database import Base
from app.models import AgentRun, DataTable, Document, User
from app.schemas import AgentInfo, AgentRunOut, SQLIn, SQLOut

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", response_model=list[AgentInfo])
def list_agents(user: User = Depends(get_current_user)):
    return [
        AgentInfo(id=a.id, name=a.name, description=a.description, capabilities=a.capabilities)
        for a in registry.all_agents()
    ]


@router.get("/runs", response_model=list[AgentRunOut])
def recent_runs(limit: int = 50, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Recent agent activity in the workspace. Everyone sees that agents ran;
    only the person who asked sees what they asked and what came back — a
    run's input is someone's chat question, and its output the answer."""
    rows = db.scalars(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(min(limit, 200))).all()
    return [
        AgentRunOut(id=r.id, agent=r.agent, status=r.status, duration_ms=r.duration_ms, created_at=r.created_at,
                    input=r.input if r.user_id == user.id else "",
                    output=r.output if r.user_id == user.id else "")
        for r in rows
    ]


@router.post("/sql", response_model=SQLOut)
def sql_assistant(body: SQLIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Natural language → safe, read-only SQL over the platform database."""
    return SQLAgent(db, user).answer(body.question)


@router.get("/sql/schema")
def sql_schema(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Live database explorer: platform tables + structured tables extracted
    from uploaded documents (advanced parsing), with row counts."""
    # Counted through the SQL agent's own guard, so each number is what this
    # person could actually query. The raw COUNT(*) used here before bypassed
    # the tenant filter: a brand-new demo workspace's SQL Studio listed 19
    # organizations, 138 documents and 64 users - every company's totals.
    # Tables the agent refuses (the tenant registry, credentials, private
    # notes) are not listed at all, and secret columns are left out.
    from app.agents.sql_agent import SECRET_COLUMNS, SENSITIVE_DENY, SQLAgent

    guard = SQLAgent(db, user)
    out = []
    for table in Base.metadata.sorted_tables:
        if table.name in SENSITIVE_DENY:
            continue
        try:
            scoped, params = guard._tenant_scope(f'SELECT COUNT(*) FROM "{table.name}"')
            with db.begin_nested():
                count = db.execute(text(scoped), params).scalar() or 0
        except Exception:  # noqa: BLE001 — refused by the guard, or not created yet
            continue
        hidden = SECRET_COLUMNS.get(table.name, set())
        out.append({"table": table.name, "rows": count,
                    "columns": [c.name for c in table.columns if c.name not in hidden]})
    for dt in db.scalars(select(DataTable).order_by(DataTable.created_at.desc()).limit(50)):
        out.append({
            "table": dt.table_name, "rows": dt.row_count,
            "columns": [c["name"] for c in json.loads(dt.columns or "[]")],
            "source": f"{dt.title} · {dt.doc_title}",
        })
    return out


# ── AI Meeting Assistant ─────────────────────────────────────────────────
class MeetingIn(BaseModel):
    transcript: str = Field(min_length=20, max_length=60_000)
    title: str = Field(default="Meeting", max_length=120)
    save_to_knowledge: bool = False


MINUTES_SYSTEM = (
    "You are the K-OS Meeting Assistant. Turn the raw transcript into crisp minutes as markdown "
    "with EXACTLY these sections: '## Summary' (3-5 sentences), '## Decisions' (bullets), "
    "'## Action Items' (bullets formatted '- [owner] task — due'). Infer owners from speaker "
    "names when present; use 'unassigned' otherwise. No preamble."
)


def _mock_minutes(transcript: str) -> str:
    """Deterministic minutes for the mock provider — keeps demos and tests reproducible."""
    sentences = [s.strip() for s in transcript.replace("\n", " ").split(".") if s.strip()]
    actionish = [s for s in sentences if any(k in s.lower() for k in ("will ", "action", "todo", "follow up", "send", "prepare", "schedule"))]
    decisionish = [s for s in sentences if any(k in s.lower() for k in ("decided", "agree", "approved", "go with", "choose"))]
    lines = ["## Summary",
             f"The meeting covered {min(len(sentences), 5)} main points across {len(transcript.split())} words of discussion. "
             "Key threads are captured below; configure a real LLM key for reasoning-based minutes.",
             "", "## Decisions"]
    lines += [f"- {s}." for s in decisionish[:4]] or ["- No explicit decisions detected."]
    lines += ["", "## Action Items"]
    lines += [f"- [unassigned] {s}." for s in actionish[:5]] or ["- No explicit action items detected."]
    return "\n".join(lines)


@router.post("/meeting")
def meeting_minutes(
    body: MeetingIn,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Transcript → structured minutes (summary, decisions, action items).
    Optionally saves transcript + minutes into the knowledge base."""
    from app.llm.provider import get_llm, safe_complete

    if get_llm().name == "mock":
        minutes = _mock_minutes(body.transcript)
    else:
        minutes = safe_complete(MINUTES_SYSTEM, f"TRANSCRIPT:\n{body.transcript[:24_000]}\n\nMINUTES:")

    doc_id = None
    if body.save_to_knowledge:
        doc = Document(
            filename=f"{body.title.replace(' ', '_').lower()}_minutes.txt",
            title=f"{body.title} — Minutes",
            doc_type="txt",
            owner_id=user.id,
            status="queued",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        dest = os.path.join(settings.UPLOAD_DIR, f"{doc.id}.txt")
        with open(dest, "w", encoding="utf-8") as f:
            f.write(f"# {body.title} — Minutes\n\n{minutes}\n\n# Full transcript\n\n{body.transcript}")
        from app.rag import pipeline

        tasks.add_task(pipeline.ingest_document, doc.id, dest)
        from app.core import storage

        tasks.add_task(storage.put, f"{doc.id}.txt", dest)  # mirror to Supabase Storage
        doc_id = doc.id

    from app.services import audit

    # Action items → kanban cards (Tasks app): every "- [owner] text" bullet
    # under the action-items heading becomes a task for this user.
    from app.models import Task, UsageEvent

    tasks_created = 0
    in_actions = False
    for line in minutes.splitlines():
        low = line.strip().lower()
        if low.startswith("#") or low.endswith(":"):
            in_actions = "action" in low
            continue
        if in_actions and line.strip().startswith(("-", "*")):
            title = line.strip().lstrip("-* ").strip()
            if len(title) > 3 and "no explicit action" not in title.lower():
                db.add(Task(title=title[:400], owner_id=user.id, source="meeting"))
                tasks_created += 1
    db.add(UsageEvent(user_id=user.id, kind="meeting", model=get_llm().name,
                      prompt_tokens=len(body.transcript) // 4, completion_tokens=len(minutes) // 4))
    db.commit()

    audit.log(db, "meeting.minutes", user.id, f"{body.title} ({len(body.transcript)} chars, saved={bool(doc_id)}, tasks={tasks_created})")
    return {"minutes": minutes, "doc_id": doc_id, "tasks_created": tasks_created}
