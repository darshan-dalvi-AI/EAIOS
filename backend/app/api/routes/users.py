from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_or_hr
from app.core.security import hash_password
from app.models import Organization, User
from app.schemas import UserCreate, UserOut, UserUpdate
from app.services import audit, plans, staff

router = APIRouter(prefix="/users", tags=["users"])

ROLES = {"admin", "hr", "manager", "employee"}
# Roles HR is allowed to assign / manage. Only an admin can create or touch
# admin/hr accounts — HR manages line staff, not the org's privileged users.
HR_ASSIGNABLE = {"manager", "employee"}


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), actor: User = Depends(require_admin_or_hr)):
    return db.scalars(select(User).order_by(User.created_at)).all()


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), actor: User = Depends(require_admin_or_hr)):
    """Create a teammate account ('hire'): email + password + role. Admin can
    create any role; HR can only create managers/employees. The creator then
    sends the credentials to the person's real inbox."""
    email = body.email.lower().strip()
    if body.role not in ROLES:
        raise HTTPException(422, "Role must be admin, hr, manager or employee")
    if actor.role == "hr" and body.role not in HR_ASSIGNABLE:
        raise HTTPException(403, "HR can only create managers and employees")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "A user with that email already exists")
    plans.enforce(db, db.get(Organization, actor.org_id) if actor.org_id else None, "seats")
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        hashed_password=hash_password(body.password),
        role=body.role,
        avatar_hue=hash(email) % 360,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit.log(db, "user.create", actor.id, f"{email} role={body.role} by={actor.role}")
    return user


@router.get("/{user_id}/removal-preview")
def removal_preview(user_id: str, db: Session = Depends(get_db),
                    actor: User = Depends(require_admin_or_hr)):
    """What removing this person would move or delete.

    The confirmation should describe what will actually happen to this
    particular account rather than reassure in the abstract — "12 documents and
    3 automations move to you" is a decision; "this cannot be undone" is not.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    try:
        staff.check_removable(db, actor, user)
    except staff.RemovalRefused as exc:
        return {"allowed": False, "reason": str(exc), "counts": {}}
    return {"allowed": True, "reason": "", "counts": staff.removal_preview(db, user)}


@router.delete("/{user_id}")
def remove_user(user_id: str, db: Session = Depends(get_db),
                actor: User = Depends(require_admin_or_hr)):
    """Remove someone from the workspace permanently.

    Their documents, automations and tasks transfer to you; their chat history,
    saved memories and personal account connections are deleted. Deactivating
    (PATCH is_active=false) is the reversible option and also frees the seat —
    this one is for people who are actually gone.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    try:
        return staff.remove_user(db, actor, user)
    except staff.RemovalRefused as exc:
        raise HTTPException(409, str(exc)) from exc


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UserUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin_or_hr),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    # HR guardrails: HR manages line staff only — it can't edit admin/hr
    # accounts, and can't promote anyone into admin or hr.
    if actor.role == "hr":
        if user.role in {"admin", "hr"}:
            raise HTTPException(403, "HR cannot modify admin or HR accounts")
        if body.role is not None and body.role not in HR_ASSIGNABLE:
            raise HTTPException(403, "HR can only assign manager or employee roles")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(422, "Invalid role")
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.full_name is not None:
        user.full_name = body.full_name
    db.commit()
    db.refresh(user)
    audit.log(db, "user.update", actor.id, f"{user.email} → role={user.role} active={user.is_active} by={actor.role}")
    return user


@router.post("/{user_id}/reset-code")
def issue_reset_code(user_id: str, db: Session = Depends(get_db),
                     actor: User = Depends(require_admin_or_hr)):
    """Give a locked-out teammate a one-time code to set a new password.

    Works with no email provider at all: the admin hands the code over in
    person or by chat, and the teammate enters it under "Forgot password?".
    The code is shown once, lives 24 hours, and the account keeps its current
    password until the code is used. Everything is audit-logged.
    """
    from app.core.config import settings
    from app.services import password_reset

    user = db.get(User, user_id)
    if user is None or user.org_id != actor.org_id:
        raise HTTPException(404, "User not found")
    if user.id == actor.id:
        raise HTTPException(400, "Use Settings → Change password for your own account.")
    if actor.role == "hr" and user.role in {"admin", "hr"}:
        raise HTTPException(403, "HR cannot reset admin or HR accounts")
    # A platform owner holds power over every workspace on this deployment, so
    # no workspace admin may take over that account by resetting it.
    if settings.is_platform_owner(user.email) and not settings.is_platform_owner(actor.email):
        raise HTTPException(403, "This account can only be reset by its owner.")
    if not user.is_active:
        raise HTTPException(409, "This account is deactivated. Reactivate it first.")
    code = password_reset.issue(db, user, "admin", issued_by=actor.id)
    audit.log(db, "user.reset_code", actor.id, f"{user.email} by={actor.role}")
    return {"code": code, "email": user.email, "expires_in_hours": 24,
            "instructions": "Give this code to the person. On the sign-in screen they choose "
                            "“Forgot password?”, then “I have a code”, and set a new password."}
