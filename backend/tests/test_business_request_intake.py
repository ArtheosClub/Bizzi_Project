"""A-20 strict DTO and authorization-before-streaming tests."""

from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.api.business_request_intake import router
from app.core.errors import register_error_handlers
from app.core.preproduction_guard import LOCAL_TEST_POLICY
from app.core.request_context import RequestIDMiddleware
from app.db.session import get_engine
from app.schemas.business_request_intake import BusinessRequestInput


@pytest.mark.parametrize("body", ["{}", "{", "[]", '{"actor_id":"synthetic"}'])
@pytest.mark.parametrize("header", [None, "Bearer synthetic-test-token", "Basic synthetic"])
def test_default_verifier_rejects_before_body_and_database(body, header, monkeypatch):
    api = FastAPI()
    register_error_handlers(api)
    api.include_router(router)
    engine = create_engine("postgresql+psycopg://bizzi@localhost:5433/bizzi_test")
    connect = Mock(side_effect=AssertionError("Unexpected connection"))
    monkeypatch.setattr(engine, "connect", connect)
    api.dependency_overrides[get_engine] = lambda: (engine, LOCAL_TEST_POLICY)
    with TestClient(RequestIDMiddleware(api)) as client:
        response = client.post(
            "/business-requests", content=body, headers={"Authorization": header} if header else {}
        )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    assert response.headers["X-Request-Id"]
    connect.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        b"{}", b"[]", b"null", b'"text"', b"{",
        b'{"problem_statement":true}',
        b'{"problem_statement":"  "}',
        b'{"problem_statement":"a","problem_statement":"b"}',
        b'{"problem_statement":"a","approval_required":null}',
        b'{"problem_statement":"a","approval_required":0}',
        b'{"problem_statement":"a","business_area":" "}',
        b'{"problem_statement":"a","urgency":"\\u0000"}',
        b'{"problem_statement":"\\ud800"}',
        b'{"problem_statement":"\xff"}',
        b'{"problem_statement":"a","type":"other"}',
    ],
)
def test_invalid_input(body):
    with pytest.raises(ValueError):
        BusinessRequestInput.from_body(body)


@pytest.mark.parametrize(
    "name,bound",
    [
        ("problem_statement", 4096), ("business_area", 120), ("urgency", 32),
        ("desired_outcome", 512), ("known_constraints", 1024),
    ],
)
def test_character_bounds_are_not_byte_bounds(name, bound):
    import json

    value = "🟠" * bound
    payload = {"problem_statement": "Synthetic", name: value}

    def encode():
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    assert getattr(BusinessRequestInput.from_body(encode()), name) == value
    payload[name] += "🟠"
    with pytest.raises(ValueError):
        BusinessRequestInput.from_body(encode())


def test_omission_false_and_whitespace_are_preserved():
    absent = BusinessRequestInput.from_body(b'{"problem_statement":" Synthetic "}')
    supplied = BusinessRequestInput.from_body(
        b'{"problem_statement":" Synthetic ","approval_required":false}'
    )
    assert absent.model_dump(exclude_unset=True) == {"problem_statement": " Synthetic "}
    assert supplied.model_dump(exclude_unset=True) == {
        "problem_statement": " Synthetic ", "approval_required": False
    }


@pytest.mark.parametrize(
    "values",
    [[], [b""], [b" leading"], [b"trailing "], [b"\x7f"], [b"a" * 129], [b"a", b"b"]],
)
def test_invalid_request_key_never_reads_body(monkeypatch, values):
    import asyncio

    from fastapi import Request, Response
    from fastapi.exceptions import RequestValidationError

    from app.api import business_request_intake

    admit = Mock()
    monkeypatch.setattr(business_request_intake, "authorize_intake_for_token", admit)

    async def receive():
        pytest.fail("Rejected header must not receive the body")

    request = Request(
        {"type": "http", "headers": [(b"idempotency-key", value) for value in values]},
        receive=receive,
    )
    with pytest.raises(RequestValidationError):
        asyncio.run(business_request_intake.create_business_request(
            request, (Mock(), LOCAL_TEST_POLICY), Mock(), Response()
        ))
    admit.assert_called_once()
