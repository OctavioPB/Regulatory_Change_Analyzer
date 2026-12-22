"""Tests for RBAC: API-key parsing, role hierarchy, and FastAPI dependencies."""
import json
from unittest.mock import patch

import pytest

from src.auth.roles import Role, has_role


# ── Role hierarchy ────────────────────────────────────────────────────────────

def test_has_role_same_level():
    assert has_role(Role.viewer, Role.viewer) is True
    assert has_role(Role.analyst, Role.analyst) is True
    assert has_role(Role.compliance_officer, Role.compliance_officer) is True
    assert has_role(Role.admin, Role.admin) is True


def test_has_role_higher_satisfies_lower():
    assert has_role(Role.admin, Role.viewer) is True
    assert has_role(Role.admin, Role.analyst) is True
    assert has_role(Role.admin, Role.compliance_officer) is True
    assert has_role(Role.compliance_officer, Role.viewer) is True
    assert has_role(Role.compliance_officer, Role.analyst) is True
    assert has_role(Role.analyst, Role.viewer) is True


def test_has_role_lower_does_not_satisfy_higher():
    assert has_role(Role.viewer, Role.analyst) is False
    assert has_role(Role.viewer, Role.compliance_officer) is False
    assert has_role(Role.viewer, Role.admin) is False
    assert has_role(Role.analyst, Role.compliance_officer) is False
    assert has_role(Role.analyst, Role.admin) is False
    assert has_role(Role.compliance_officer, Role.admin) is False


# ── Key map parsing ───────────────────────────────────────────────────────────

def test_key_map_dev_mode_empty_string():
    """Empty api_keys → dev mode → empty map."""
    from src.auth import dependencies

    # Clear lru_cache before patching
    dependencies._key_map.cache_clear()
    with patch.object(dependencies.settings, "api_keys", "{}"):
        km = dependencies._key_map()
    assert km == {}
    dependencies._key_map.cache_clear()


def test_key_map_parses_valid_json():
    from src.auth import dependencies

    keys_json = json.dumps({"sk-admin": "admin", "sk-view": "viewer"})
    dependencies._key_map.cache_clear()
    with patch.object(dependencies.settings, "api_keys", keys_json):
        km = dependencies._key_map()
    assert km == {"sk-admin": Role.admin, "sk-view": Role.viewer}
    dependencies._key_map.cache_clear()


def test_key_map_invalid_json_returns_empty():
    from src.auth import dependencies

    dependencies._key_map.cache_clear()
    with patch.object(dependencies.settings, "api_keys", "not-json"):
        km = dependencies._key_map()
    assert km == {}
    dependencies._key_map.cache_clear()


def test_key_map_unknown_role_raises():
    from src.auth import dependencies

    keys_json = json.dumps({"sk-bad": "superuser"})
    dependencies._key_map.cache_clear()
    with patch.object(dependencies.settings, "api_keys", keys_json):
        km = dependencies._key_map()
    # Invalid role value → caught by except → returns {}
    assert km == {}
    dependencies._key_map.cache_clear()


# ── get_current_user ─────────────────────────────────────────────────────────

class _FakeUser:
    def __init__(self, role="compliance_officer"):
        import uuid
        self.id = uuid.uuid4()
        self.name = "Ana Pérez"
        self.email = "ana@example.com"
        self.role = role


@pytest.fixture
def auth(monkeypatch):
    """Patch service keys and the user repository; no database is touched."""
    from src.auth import dependencies

    state = {"users": {}, "any": False}

    async def get_active_by_key(_db, key):
        return state["users"].get(key)

    async def any_exist(_db):
        return state["any"] or bool(state["users"])

    monkeypatch.setattr(dependencies.user_repo, "get_active_by_key", get_active_by_key)
    monkeypatch.setattr(dependencies.user_repo, "any_exist", any_exist)

    def configure(api_keys="{}", users=None, any_exist=False):
        monkeypatch.setattr(dependencies.settings, "api_keys", api_keys)
        dependencies._key_map.cache_clear()
        state["users"] = users or {}
        state["any"] = any_exist

    yield configure
    dependencies._key_map.cache_clear()


async def test_dev_mode_when_no_keys_and_no_users(auth):
    from src.auth import dependencies

    auth()
    principal = await dependencies.get_current_user(api_key=None, db=None)
    assert principal.role == Role.admin and principal.kind == "dev"
    assert principal.actor == "dev" and principal.user_id is None


async def test_service_key_has_role_but_no_person(auth):
    from src.auth import dependencies

    auth(api_keys=json.dumps({"sk-analyst": "analyst"}))
    principal = await dependencies.get_current_user(api_key="sk-analyst", db=None)
    assert principal.role == Role.analyst and principal.kind == "service"
    assert principal.actor == "service:analyst"


async def test_personal_key_resolves_the_named_user(auth):
    from src.auth import dependencies

    user = _FakeUser()
    auth(users={"rca_personal": user})
    principal = await dependencies.get_current_user(api_key="rca_personal", db=None)
    assert principal.kind == "user" and principal.name == "Ana Pérez"
    assert principal.role == Role.compliance_officer
    assert principal.user_id == user.id and principal.actor == "ana@example.com"


async def test_missing_key_is_401_once_service_keys_exist(auth):
    from fastapi import HTTPException
    from src.auth import dependencies

    auth(api_keys=json.dumps({"sk-analyst": "analyst"}))
    with pytest.raises(HTTPException) as exc_info:
        await dependencies.get_current_user(api_key=None, db=None)
    assert exc_info.value.status_code == 401


async def test_missing_key_is_401_once_any_user_exists(auth):
    """Deactivated users still count: auth never silently turns itself off again."""
    from fastapi import HTTPException
    from src.auth import dependencies

    auth(any_exist=True)
    with pytest.raises(HTTPException) as exc_info:
        await dependencies.get_current_user(api_key=None, db=None)
    assert exc_info.value.status_code == 401


async def test_unknown_key_is_403(auth):
    from fastapi import HTTPException
    from src.auth import dependencies

    auth(api_keys=json.dumps({"sk-analyst": "analyst"}), users={"rca_personal": _FakeUser()})
    with pytest.raises(HTTPException) as exc_info:
        await dependencies.get_current_user(api_key="sk-wrong", db=None)
    assert exc_info.value.status_code == 403


# ── require_role / require_person ────────────────────────────────────────────

def _principal(role, kind="user"):
    from src.auth.dependencies import Principal
    return Principal(role=role, kind=kind, name="x")


def test_require_role_passes_when_sufficient():
    from src.auth.dependencies import require_role

    checker = require_role(Role.analyst)
    principal = _principal(Role.admin)
    assert checker(principal=principal) is principal


def test_require_role_raises_403_when_insufficient():
    from fastapi import HTTPException
    from src.auth.dependencies import require_role

    checker = require_role(Role.compliance_officer)
    with pytest.raises(HTTPException) as exc_info:
        checker(principal=_principal(Role.analyst))
    assert exc_info.value.status_code == 403


def test_require_person_refuses_service_keys_only():
    from fastapi import HTTPException
    from src.auth.dependencies import require_person

    require_person(_principal(Role.admin, "user"))
    require_person(_principal(Role.admin, "dev"))
    with pytest.raises(HTTPException) as exc_info:
        require_person(_principal(Role.admin, "service"))
    assert exc_info.value.status_code == 403


# ── Personal keys ────────────────────────────────────────────────────────────

def test_personal_keys_are_random_and_stored_as_digest():
    from src.auth.keys import KEY_PREFIX, key_digest, new_key, visible_prefix

    a, b = new_key(), new_key()
    assert a != b and a.startswith(KEY_PREFIX) and len(a) > 40
    assert key_digest(a) == key_digest(a) and len(key_digest(a)) == 64
    assert a not in key_digest(a)
    assert visible_prefix(a) == a[:12]
