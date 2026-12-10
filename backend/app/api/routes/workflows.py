"""Workflows API — CRUD + execution for the Automations app."""
import json

import hashlib
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models import Organization, User, Workflow, WorkflowHook, WorkflowRun
from app.schemas import WorkflowApprovalIn, WorkflowIn, WorkflowOut, WorkflowRunIn, WorkflowRunOut
from app.services import audit, plans, workflows as engine

router = APIRouter(prefix="/workflows", tags=["workflows"])
# The public endpoint an outside system calls. No bearer token — the secret
# in the URL is the credential — so it lives on its own router.
hooks_router = APIRouter(prefix="/hooks", tags=["workflows"])

TRIGGERS = ("manual", "upload", "schedule", "webhook")
MAX_HOOK_BODY = 64_000


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _get_owned(db: Session, user: User, wf_id: str) -> Workflow:
    wf = db.get(Workflow, wf_id)
    if wf is None:
        raise HTTPException(404, "Workflow not found")
    if user.role != "admin" and wf.owner_id != user.id:
        raise HTTPException(403, "Only the owner or an admin can modify this workflow")
    return wf


@router.get("", response_model=list[WorkflowOut])
def list_workflows(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(select(Workflow).order_by(Workflow.updated_at.desc())).all()


def _gate_enabling(db: Session, user: User) -> None:
    """Building an automation is free; leaving one running unattended is the
    paid part. The gate is on the switch, not on the canvas — a workspace can
    design its whole process and see exactly what it would get."""
    plans.enforce(db, db.get(Organization, user.org_id) if user.org_id else None, "automations")


@router.post("", response_model=WorkflowOut, status_code=201)
def create_workflow(body: WorkflowIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if body.trigger not in TRIGGERS:
        raise HTTPException(422, "trigger must be manual | upload | schedule | webhook")
    if body.enabled:
        _gate_enabling(db, user)
    wf = Workflow(
        name=body.name, description=body.description, owner_id=user.id, trigger=body.trigger,
        nodes=json.dumps(body.nodes), edges=json.dumps(body.edges), enabled=body.enabled,
    )
    db.add(wf)
    db.commit()
    db.refresh(wf)
    audit.log(db, "workflow.create", user.id, body.name)
    return wf


@router.put("/{wf_id}", response_model=WorkflowOut)
def update_workflow(wf_id: str, body: WorkflowIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    wf = _get_owned(db, user, wf_id)
    if body.trigger not in TRIGGERS:
        raise HTTPException(422, "trigger must be manual | upload | schedule | webhook")
    if body.enabled and not wf.enabled:      # only the off → on transition costs
        _gate_enabling(db, user)
    wf.name, wf.description, wf.trigger = body.name, body.description, body.trigger
    wf.nodes, wf.edges, wf.enabled = json.dumps(body.nodes), json.dumps(body.edges), body.enabled
    db.commit()
    db.refresh(wf)
    return wf


@router.delete("/{wf_id}", status_code=204)
def delete_workflow(wf_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    wf = _get_owned(db, user, wf_id)
    db.query(WorkflowRun).filter(WorkflowRun.workflow_id == wf.id).delete()
    db.delete(wf)
    db.commit()
    audit.log(db, "workflow.delete", user.id, wf.name)


@router.post("/{wf_id}/run", response_model=WorkflowRunOut)
def run_workflow(wf_id: str, body: WorkflowRunIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    wf = db.get(Workflow, wf_id)
    if wf is None:
        raise HTTPException(404, "Workflow not found")
    return engine.execute(db, wf, body.input, trigger="manual", actor=user)


@router.get("/{wf_id}/runs", response_model=list[WorkflowRunOut])
def workflow_runs(wf_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if db.get(Workflow, wf_id) is None:
        raise HTTPException(404, "Workflow not found")
    return db.scalars(
        select(WorkflowRun).where(WorkflowRun.workflow_id == wf_id)
        .order_by(WorkflowRun.created_at.desc()).limit(20)
    ).all()


@router.post("/runs/{run_id}/approve", response_model=WorkflowRunOut)
def approve_run(run_id: str, decision: WorkflowApprovalIn,
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Human-in-the-Loop: approve or reject a paused workflow run.
    Only admins and managers can sign off on high-stakes automations."""
    if user.role not in ("admin", "manager"):
        raise HTTPException(403, "Only an admin or manager can approve automations")
    run = db.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    if run.status != "awaiting_approval":
        raise HTTPException(409, f"Run is not awaiting approval (status: {run.status})")
    audit.log(db, "workflow.approve" if decision.approved else "workflow.reject", user.id, run_id)
    return engine.resume(db, run, approved=decision.approved, actor=user)



# ── Webhook trigger ──────────────────────────────────────────────────────
@router.get("/{wf_id}/hook")
def hook_status(wf_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    wf = _get_owned(db, user, wf_id)
    h = db.scalar(select(WorkflowHook).where(WorkflowHook.workflow_id == wf.id))
    if h is None:
        return {"exists": False}
    return {"exists": True, "call_count": h.call_count,
            "created_at": h.created_at.isoformat(),
            "last_used_at": h.last_used_at.isoformat() if h.last_used_at else None}


@router.post("/{wf_id}/hook")
def create_hook(wf_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Create — or rotate — the secret URL that starts this workflow. The URL
    is shown once; only its hash is stored, and rotating kills the old one."""
    from app.llm.provider import public_url

    wf = _get_owned(db, user, wf_id)
    token = "kh_" + secrets.token_urlsafe(32)
    h = db.scalar(select(WorkflowHook).where(WorkflowHook.workflow_id == wf.id))
    if h is None:
        h = WorkflowHook(workflow_id=wf.id, token_hash=_hash_token(token), created_by=user.id)
        db.add(h)
    else:
        h.token_hash = _hash_token(token)
        h.call_count = 0
        h.last_used_at = None
    if wf.trigger != "webhook":
        wf.trigger = "webhook"
    db.commit()
    audit.log(db, "workflow.hook.create", user.id, wf.name)
    url = f"{public_url()}/api/hooks/{token}"
    return {"url": url, "shown_once": True,
            "example": f"curl -X POST {url} -H 'Content-Type: application/json' -d '{{\"text\": \"hello\"}}'"}


@router.delete("/{wf_id}/hook", status_code=204)
def delete_hook(wf_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    wf = _get_owned(db, user, wf_id)
    db.query(WorkflowHook).filter(WorkflowHook.workflow_id == wf.id).delete(synchronize_session=False)
    db.commit()
    audit.log(db, "workflow.hook.delete", user.id, wf.name)


def _run_from_hook(workflow_id: str, input_text: str) -> None:
    from datetime import datetime, timezone

    from app.core.database import SessionLocal

    with SessionLocal() as db:
        wf = db.get(Workflow, workflow_id)
        if wf is None:
            return
        db.info["org_id"] = wf.org_id         # everything the run creates stays in this workspace
        try:
            engine.execute(db, wf, input_text, trigger="webhook")
        finally:
            h = db.scalar(select(WorkflowHook).where(WorkflowHook.workflow_id == wf.id))
            if h is not None:
                h.call_count = (h.call_count or 0) + 1
                h.last_used_at = datetime.now(timezone.utc)
                db.commit()


@hooks_router.post("/{token}", status_code=202)
async def call_hook(token: str, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Start a workflow from outside K-OS. The request body (JSON or text, up to
    64 KB) becomes the run's input. Answers 202 at once; the run continues in
    the background and appears in the Automations app."""
    if not token.startswith("kh_") or len(token) > 100:
        raise HTTPException(404, "Unknown hook")
    h = db.scalar(select(WorkflowHook).where(WorkflowHook.token_hash == _hash_token(token)))
    if h is None:
        raise HTTPException(404, "Unknown hook")
    wf = db.get(Workflow, h.workflow_id)
    if wf is None or wf.trigger != "webhook":
        raise HTTPException(404, "Unknown hook")
    if not wf.enabled:
        raise HTTPException(409, "This automation is switched off")
    org = db.get(Organization, wf.org_id) if wf.org_id else None
    if org is not None and org.status == "suspended":
        raise HTTPException(403, "This workspace is suspended")
    raw = await request.body()
    if len(raw) > MAX_HOOK_BODY:
        raise HTTPException(413, "Body too large (64 KB max)")
    text = raw.decode("utf-8", errors="replace")
    try:
        parsed = json.loads(text) if text.strip() else {}
        input_text = parsed.get("text") if isinstance(parsed, dict) and isinstance(parsed.get("text"), str) \
            else json.dumps(parsed, indent=2, ensure_ascii=False)
    except json.JSONDecodeError:
        input_text = text
    tasks.add_task(_run_from_hook, wf.id, (input_text or "Webhook call")[:2000])
    return {"accepted": True, "workflow": wf.name}
