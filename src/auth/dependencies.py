"""FastAPI security dependencies: who is calling, and may they do this.

Two kinds of keys go in the `X-API-Key` header:

- **Personal keys** belong to a named user in the `users` table (created by an admin through
  `POST /api/v1/users/` or `scripts/create_user.py`). Only their SHA-256 digest is stored.
  Every decision made with one is attributed to that person.
- **Service keys** come from the `API_KEYS` environment variable, a JSON map of key to role:

      API_KEYS={"sk-ci-xxx": "analyst", "sk-read-zzz": "viewer"}

  They are meant for automation. They carry a role but no person, so they cannot sign review
  decisions (`require_person`).

When neither exists (no `API_KEYS` and no user ever created) auth is disabled and every request
runs as admin, so the server works out of the box in development. Creating the first user turns
auth on; deactivating users never turns it off again.
"""
import json
import logging
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.roles import Role, has_role
from src.config import settings
from src.database import get_db
from src.repositories import user_repo

logger = logging.getLogger(__name__)

_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass(frozen=True)
class Principal:
    """The caller of a request."""

    role: Role
    kind: Literal["user", "service", "dev"]
    name: str
    user_id: uuid.UUID | None = None
    email: str | None = None

    @property
    def actor(self) -> str:
        """Identifier written to the audit log."""
        if self.kind == "user":
            return self.email or str(self.user_id)
        if self.kind == "service":
            return f"service:{self.role.value}"
        return "dev"


DEV_PRINCIPAL = Principal(role=Role.admin, kind="dev", name="Development (auth disabled)")


@lru_cache(maxsize=1)
def _key_map() -> dict[str, Role]:
    """Parse the API_KEYS env var (service keys) once and cache the result."""
    raw = getattr(settings, "api_keys", "{}")
    if not raw or raw == "{}":
        return {}
    try:
        parsed = json.loads(raw)
        return {k: Role(v) for k, v in parsed.items()}
    except Exception as exc:
        logger.warning("Failed to parse API_KEYS: %s — service keys disabled", exc)
        return {}


async def get_current_user(
    api_key: str | None = Security(_KEY_HEADER),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    """Resolve the caller from the X-API-Key header.

    - Service key (API_KEYS)                → service principal (no DB query)
    - Personal key of an active user        → that user
    - Any other key                         → 403
    - No key, and keys or users exist       → 401
    - No key, no API_KEYS, no user ever     → admin (development)
    """
    key_map = _key_map()

    if api_key:
        role = key_map.get(api_key)
        if role is not None:
            return Principal(role=role, kind="service", name=f"Service key ({role.value})")
        user = await user_repo.get_active_by_key(db, api_key)
        if user is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid API key")
        return Principal(role=Role(user.role), kind="user", name=user.name,
                         user_id=user.id, email=user.email)

    if key_map or await user_repo.any_exist(db):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-API-Key header required",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return DEV_PRINCIPAL


def require_role(minimum: Role):
    """Return a FastAPI dependency that enforces a minimum role level and yields the caller."""
    def _check(principal: Principal = Depends(get_current_user)) -> Principal:
        if not has_role(principal.role, minimum):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{minimum.value}' or higher required (yours: '{principal.role.value}')",
            )
        return principal
    return _check


def require_person(principal: Principal) -> None:
    """Decisions must be attributable: refuse service keys (a role without a person)."""
    if principal.kind == "service":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is recorded under a person's name: use a personal API key, "
                   "not a service key",
        )


# Pre-built dependencies for the four permission tiers
RequireViewer = Depends(require_role(Role.viewer))
RequireAnalyst = Depends(require_role(Role.analyst))
RequireComplianceOfficer = Depends(require_role(Role.compliance_officer))
RequireAdmin = Depends(require_role(Role.admin))
