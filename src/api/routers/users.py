"""Named users: who am I, and admin management of people and their personal API keys.

A personal key is returned exactly once, by create and rotate-key; only its digest is stored.
Users are deactivated, never deleted, so past decisions keep pointing at them.
"""
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import Principal, RequireAdmin, RequireViewer
from src.auth.roles import Role
from src.database import get_db
from src.repositories import audit_repo, user_repo

router = APIRouter(prefix="/users", tags=["users"])

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class MeOut(BaseModel):
    name: str
    email: str | None
    role: Role
    kind: str  # "user" | "service" | "dev"
    auth_enabled: bool


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    role: Role
    is_active: bool
    key_prefix: str
    created_at: datetime


class UserWithKey(UserOut):
    api_key: str  # shown once; store it now


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(max_length=254)
    role: Role

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("not a valid email address")
        return v


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Role | None = None
    is_active: bool | None = None


@router.get("/me", response_model=MeOut)
async def me(principal: Principal = RequireViewer) -> MeOut:
    """The caller's identity, as the UI shows it."""
    return MeOut(name=principal.name, email=principal.email, role=principal.role,
                 kind=principal.kind, auth_enabled=principal.kind != "dev")


@router.get("/", response_model=list[UserOut], dependencies=[RequireAdmin])
async def list_users(db: AsyncSession = Depends(get_db)) -> list:
    return await user_repo.list_all(db)


@router.post("/", response_model=UserWithKey, status_code=201)
async def create_user(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    principal: Principal = RequireAdmin,
) -> UserWithKey:
    """Create a person and return their personal key (once).

    The first user must be an admin: creating it turns authentication on, and someone has to be
    able to manage the rest.
    """
    if not await user_repo.any_exist(db) and body.role != Role.admin:
        raise HTTPException(status_code=400, detail="The first user must be an admin")
    if await user_repo.get_by_email(db, body.email) is not None:
        raise HTTPException(status_code=409, detail="A user with that email already exists")

    user, key = await user_repo.create(db, name=body.name, email=body.email, role=body.role.value)
    await audit_repo.log(db, action="user_created", entity_type="User", entity_id=str(user.id),
                         detail=f"{user.email} role={user.role}", actor=principal.actor)
    return UserWithKey(**UserOut.model_validate(user).model_dump(), api_key=key)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    principal: Principal = RequireAdmin,
) -> UserOut:
    """Rename, change the role of, deactivate or reactivate a user."""
    user = await user_repo.get(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    is_self = principal.user_id == user.id
    if is_self and (body.is_active is False or (body.role is not None and body.role != Role.admin)):
        raise HTTPException(status_code=400,
                            detail="You cannot deactivate yourself or remove your own admin role")

    changes = []
    if body.name is not None and body.name.strip() != user.name:
        user.name = body.name.strip()
        changes.append(f"name={user.name}")
    if body.role is not None and body.role.value != user.role:
        user.role = body.role.value
        changes.append(f"role={user.role}")
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        changes.append("activated" if body.is_active else "deactivated")
    if changes:
        await audit_repo.log(db, action="user_updated", entity_type="User", entity_id=str(user.id),
                             detail=f"{user.email} " + ", ".join(changes), actor=principal.actor)
    return UserOut.model_validate(user)


@router.post("/{user_id}/rotate-key", response_model=UserWithKey)
async def rotate_key(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = RequireAdmin,
) -> UserWithKey:
    """Issue a new personal key; the old one stops working immediately."""
    user = await user_repo.get(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    key = user_repo.rotate_key(user)
    await db.flush()
    await audit_repo.log(db, action="user_key_rotated", entity_type="User", entity_id=str(user.id),
                         detail=user.email, actor=principal.actor)
    return UserWithKey(**UserOut.model_validate(user).model_dump(), api_key=key)
