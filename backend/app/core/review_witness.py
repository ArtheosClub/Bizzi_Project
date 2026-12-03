"""Process-local hand-off between the confirmed Result insert and Review."""

from dataclasses import dataclass
from threading import Lock
from uuid import UUID
from weakref import WeakSet


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True)
class _FreshResult:
    result_id: UUID
    workspace_id: UUID
    recording_invocation_id: UUID


_issued: WeakSet[_FreshResult] = WeakSet()
_lock = Lock()


def _issue(result_id: UUID, workspace_id: UUID, recording_invocation_id: UUID) -> _FreshResult:
    witness = _FreshResult(result_id, workspace_id, recording_invocation_id)
    with _lock:
        _issued.add(witness)
    return witness


def _consume(witness: _FreshResult) -> bool:
    with _lock:
        if type(witness) is not _FreshResult or witness not in _issued:
            return False
        _issued.remove(witness)
        return True
