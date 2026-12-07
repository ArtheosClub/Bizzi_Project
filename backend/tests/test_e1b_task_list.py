"""Synthetic PostgreSQL and HTTP proofs for the first bounded Task list."""

import base64
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, delete, event, text
from sqlalchemy.orm import sessionmaker

from app import main
from app.api.business_request_intake import get_token_verifier
from app.core.authentication import VerifiedIdentity
from app.core.authorization import AuthorizationService
from app.core.errors import UnauthenticatedError
from app.core.preproduction_guard import POLICY_KEY, require_engine
from app.core.request_context import RequestIDMiddleware
from app.models import Task, User, Workspace, WorkspaceMembership
from app.repositories import context_source_repository
from app.services.task_view_service import _ListAuthorization
from tests.test_b_journey_api import _assert_code, _snapshot

STAMP = datetime(2026, 11, 6, 7, tzinfo=UTC)


@pytest.fixture
def accounts(execution_policy):
    engine = create_engine(os.environ["DATABASE_URL"])
    require_engine(engine, execution_policy)
    sessions = sessionmaker(bind=engine, info={POLICY_KEY: execution_policy})
    workspaces, users, identities = {}, {}, {}
    with sessions.begin() as db:
        for name in ("one", "two"):
            subject = str(uuid4())
            user = User(auth_issuer="synthetic-e1b", auth_subject=subject)
            db.add(user)
            db.flush()
            workspace = Workspace(owner_id=user.id, name=f"Synthetic list {name}")
            db.add(workspace)
            db.flush()
            db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
            workspaces[name] = workspace.id
            users[name] = user.id
            identities[name] = VerifiedIdentity("synthetic-e1b", subject)

    class ListVerifier:
        def verify(self, token: str):
            if token not in identities:
                raise UnauthenticatedError()
            return identities[token]

    app = main.create_application(execution_policy)
    app.dependency_overrides[get_token_verifier] = ListVerifier
    try:
        with TestClient(RequestIDMiddleware(app)) as client:
            yield client, sessions, workspaces, users
    finally:
        with sessions.begin() as db:
            for model in (Task, WorkspaceMembership):
                db.execute(delete(model).where(model.workspace_id.in_(workspaces.values())))
            db.execute(delete(Workspace).where(Workspace.id.in_(workspaces.values())))
            db.execute(delete(User).where(User.id.in_(users.values())))
        engine.dispose()


def _get(client, params=None, *, bearer="one"):
    headers = {"Authorization": f"Bearer {bearer}"} if bearer is not None else {}
    return client.get("/tasks", headers=headers, params=params)


def _token(workspace, task_id=None, **changes):
    claims = {
        "c": "2026-11-06T07:00:00.000000Z",
        "i": str(task_id or UUID(int=1)),
        "v": 1,
        "w": str(workspace),
    } | changes
    return _b64(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode())


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _seed(sessions, workspace, stamps):
    ids = [uuid4() for _ in stamps]
    with sessions.begin() as db:
        db.add_all(
            [
                Task(id=task_id, workspace_id=workspace, created_at=stamp, phase="active")
                for task_id, stamp in zip(ids, stamps, strict=True)
            ]
        )
    return ids


def test_unauthenticated_precedes_input_and_opens_no_sql(accounts):
    client, _, _, _ = accounts
    statements = []

    def record(*args):
        statements.append(True)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        for bearer in (None, "invalid"):
            reply = _get(client, {"page_size": "invalid", "unknown": "value"}, bearer=bearer)
            _assert_code(reply, 401, "unauthenticated")
        assert statements == []
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_scope_uses_explicit_owner_authority_before_task_query(accounts, monkeypatch):
    client, sessions, spaces, users = accounts
    original = _ListAuthorization.assert_owner
    assert original is AuthorizationService.assert_task_list
    checked = []

    def verify(*args, **kwargs):
        assert kwargs["workspace_id"] == spaces["one"] == kwargs["resource_workspace_id"]
        original(*args, **kwargs)
        checked.append(True)

    read = context_source_repository.list_tasks

    def query(*args, **kwargs):
        assert checked
        return read(*args, **kwargs)

    monkeypatch.setattr(_ListAuthorization, "assert_owner", verify)
    monkeypatch.setattr(context_source_repository, "list_tasks", query)
    assert _get(client).json() == {"items": [], "next_page_token": None}
    assert checked == [True]
    checked.clear()
    with sessions.begin() as db:
        db.execute(delete(WorkspaceMembership).where(WorkspaceMembership.user_id == users["one"]))
    _assert_code(_get(client, {"page_token": "wrong"}), 404, "not_found")
    assert checked == []


@pytest.mark.parametrize(
    "params",
    [{"page_size": value} for value in ("0", "51", "-1", "+1", "01", " 1", "1.0", "１", "")]
    + [
        {"unknown": "do not reflect"},
        [("page_size", "1"), ("page_size", "2")],
        [("page_token", "a"), ("page_token", "b")],
        {"page_token": ""},
        {"page_token": "a" * 513},
    ],
)
def test_raw_parameter_rejections(accounts, params):
    client, _, _, _ = accounts
    reply = _get(client, params)
    _assert_code(reply, 422, "validation_error")
    assert "do not reflect" not in reply.text


@pytest.mark.parametrize(
    "change",
    [
        {"v": 2},
        {"v": True},
        {"v": 1.0},
        {"i": 1},
        {"i": "invalid"},
        {"c": 1},
        {"c": "2026-11-31T07:00:00.000000Z"},
        {"c": "2026-11-06T07:00:00Z"},
        {"c": "2026-11-06T08:00:00.000000+01:00"},
        {"extra": 1},
    ],
)
def test_cursor_rejects_malformed_claims(accounts, change):
    client, _, spaces, _ = accounts
    token = _token(spaces["one"], **change)
    reply = _get(client, {"page_token": token})
    _assert_code(reply, 422, "validation_error")
    assert token not in reply.text and reply.json()["error"]["details"][0]["field"] == "page_token"


def test_cursor_rejects_encoding_and_duplicates(accounts):
    client, _, spaces, _ = accounts
    valid = _token(spaces["one"])
    duplicate = base64.urlsafe_b64decode(valid + "=" * (-len(valid) % 4))[:-1] + b',"v":1}'
    for cursor in (valid + "=", "+/", "a", _b64(b"\xff"), _b64(duplicate), _b64(b'{"v":NaN}')):
        _assert_code(_get(client, {"page_token": cursor}), 422, "validation_error")


def test_first_page_limits_ties_and_cross_workspace_isolation(accounts):
    client, sessions, spaces, _ = accounts
    stamps = [STAMP + timedelta(days=1)] + [STAMP] * 51 + [STAMP - timedelta(days=1)]
    own = _seed(sessions, spaces["one"], stamps)
    foreign = _seed(sessions, spaces["two"], [STAMP, STAMP, STAMP])
    expected = [
        str(task_id)
        for task_id, _ in sorted(
            zip(own, stamps, strict=True), key=lambda pair: (-pair[1].timestamp(), pair[0])
        )
    ]
    baseline = _snapshot((None, sessions, None, None, None))
    first = _get(client).json()
    assert len(first["items"]) == 20
    assert set(first) == {"items", "next_page_token"}
    assert all(set(item) == {"id", "phase", "created_at"} for item in first["items"])
    assert [row["id"] for row in first["items"]] == expected[:20]
    assert first["next_page_token"] == _token(spaces["one"], UUID(expected[19]))
    assert len(_get(client, {"page_size": "50"}).json()["items"]) == 50
    assert len(_get(client, {"page_size": "1"}).json()["items"]) == 1
    gathered = []
    params = {"page_size": "7"}
    for _ in range(10):
        page = _get(client, params).json()
        gathered.extend(row["id"] for row in page["items"])
        if page["next_page_token"] is None:
            break
        params["page_token"] = page["next_page_token"]
    assert gathered == expected
    assert _get(
        client, {"page_token": _token(spaces["one"], c="2000-01-01T00:00:00.000000Z")}
    ).json() == {
        "items": [],
        "next_page_token": None,
    }
    foreign_page = _get(client, {"page_size": "1"}, bearer="two").json()
    assert foreign_page["items"][0]["id"] == str(min(foreign))
    _assert_code(
        _get(client, {"page_token": foreign_page["next_page_token"]}), 422, "validation_error"
    )
    positioned = _get(client, {"page_token": _token(spaces["one"], foreign[0])}).json()
    assert all(item["id"] in expected for item in positioned["items"])
    _assert_code(
        client.get(f"/tasks/{own[0]}", headers={"Authorization": "Bearer one"}), 404, "not_found"
    )
    assert _snapshot((None, sessions, None, None, None)) == baseline


def test_snapshot_hides_concurrent_insert_until_next_request(accounts, monkeypatch):
    client, sessions, spaces, _ = accounts
    original = context_source_repository.list_tasks
    (old,) = _seed(sessions, spaces["one"], [STAMP])
    inserted = []

    def race(session, *args, **kwargs):
        assert session.scalar(text("SHOW transaction_read_only")) == "on"
        assert session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        if not inserted:
            inserted.extend(_seed(sessions, spaces["one"], [STAMP + timedelta(days=1)]))
        return original(session, *args, **kwargs)

    monkeypatch.setattr(context_source_repository, "list_tasks", race)
    params = {"page_size": "1"}
    assert _get(client, params).json()["items"][0]["id"] == str(old)
    assert _get(client, params).json()["items"][0]["id"] == str(inserted[0])


def test_default_app_excludes_list():
    with TestClient(main.app) as client:
        for bearer in (None, "synthetic-test-token"):
            _assert_code(_get(client, bearer=bearer), 404, "not_found")
