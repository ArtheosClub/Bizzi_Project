from datetime import datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.preproduction_guard import ScopeViolationError
from app.services.spend_ledger_service import _evidence_valid, _utc, change, reserve


@pytest.mark.parametrize("call", [reserve, change])
def test_unadmitted_session_refuses_before_sql(call):
    db = Mock(info={})
    with pytest.raises(ScopeViolationError):
        call(db, uuid4(), uuid4(), None)
    db.get_bind.assert_not_called()
    db.execute.assert_not_called()
    db.flush.assert_not_called()


@pytest.mark.parametrize(
    ("ref", "charge"),
    [
        ("evidence", True),
        ("evidence", 1.0),
        ("evidence", -1),
        ("evidence", 2**63),
        ("", 1),
        ("x" * 257, 1),
        (None, 1),
    ],
)
def test_adverse_evidence_shape_refusal(ref, charge):
    assert not _evidence_valid("settled", ref, charge)


def test_uncertain_evidence_and_untrusted_clock():
    assert _evidence_valid("held", None, None)
    assert not _evidence_valid("held", None, 0)
    assert not _evidence_valid("no_charge", "proof", False)
    with pytest.raises(ValueError, match="trusted UTC"):
        _utc(lambda: datetime(2030, 1, 1))
