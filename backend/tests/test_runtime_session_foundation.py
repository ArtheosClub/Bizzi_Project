"""A-16 schema and application-boundary checks."""

import ast
import re
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import DateTime, UniqueConstraint, inspect, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import IntegrityError

from app.db.base import Base
from app.models import AgentDefinition, RuntimeSession, Task

TABLE = "runtime_sessions"
FOREIGN_KEYS = {
    "fk_runtime_sessions_workspace_id_workspaces": ("workspace_id", "workspaces"),
    "fk_runtime_sessions_task_id_tasks": ("task_id", "tasks"),
    "fk_runtime_sessions_agent_definition_id_agent_definitions": (
        "agent_definition_id",
        "agent_definitions",
    ),
}
INDEX = "ix_runtime_sessions_workspace_id"


def test_exact_schema_and_model_registration(identity_db):
    metadata = inspect(identity_db.connection())
    columns = metadata.get_columns(TABLE)
    assert [(c["name"], c["nullable"]) for c in columns] == [
        ("id", False),
        ("workspace_id", False),
        ("task_id", True),
        ("agent_definition_id", True),
        ("created_at", False),
        ("phase", True),
        ("state_version", True),
        ("disposition", True),
    ]
    assert all(isinstance(c["type"], UUID) and c["default"] is None for c in columns[:4])
    timestamp = columns[4]
    assert isinstance(timestamp["type"], DateTime) and timestamp["type"].timezone
    assert timestamp["default"] == "now()"
    primary_key = metadata.get_pk_constraint(TABLE)
    assert primary_key["name"] == "pk_runtime_sessions"
    assert primary_key["constrained_columns"] == ["id"]
    assert not primary_key.get("dialect_options", {}).get("postgresql_include")
    assert {
        fk["name"]: (fk["constrained_columns"], fk["referred_table"], fk["referred_columns"])
        for fk in metadata.get_foreign_keys(TABLE)
    } == {name: ([column], target, ["id"]) for name, (column, target) in FOREIGN_KEYS.items()}
    rules = identity_db.execute(
        text("""
        SELECT conname, confupdtype, confdeltype, condeferrable, condeferred
        FROM pg_constraint
        WHERE conrelid = 'public.runtime_sessions'::regclass AND contype = 'f'
    """)
    )
    assert {tuple(row) for row in rules} == {
        (name, "a", "a", False, False) for name in FOREIGN_KEYS
    }
    assert [
        (
            index["name"],
            index["column_names"],
            index["unique"],
            index.get("dialect_options", {}).get("postgresql_using", "btree"),
        )
        for index in metadata.get_indexes(TABLE)
    ] == [
        (INDEX, ["workspace_id"], False, "btree"),
        ("uq_runtime_sessions_id_workspace_id", ["id", "workspace_id"], True, "btree"),
        ("uq_runtime_sessions_running_task", ["task_id"], True, "btree"),
    ]
    assert {
        (item["name"], tuple(item["column_names"]))
        for item in metadata.get_unique_constraints(TABLE)
    } == {("uq_runtime_sessions_id_workspace_id", ("id", "workspace_id"))}
    assert {c["name"] for c in metadata.get_check_constraints(TABLE)} == {
        "ck_runtime_sessions_running_task", "ck_runtime_sessions_valid_lifecycle",
        "ck_runtime_sessions_valid_disposition",
    }
    model = Base.metadata.tables[TABLE]
    assert model is RuntimeSession.__table__
    assert [(c.name, c.nullable) for c in model.columns] == [
        (c["name"], c["nullable"]) for c in columns
    ]
    assert set(model.primary_key.columns.keys()) == {"id"}
    assert {
        (item.name, tuple(item.columns.keys()))
        for item in model.constraints if isinstance(item, UniqueConstraint)
    } == {("uq_runtime_sessions_id_workspace_id", ("id", "workspace_id"))}
    assert {
        fk.name: (fk.column_keys, fk.elements[0].target_fullname)
        for fk in model.foreign_key_constraints
    } == {name: ([column], f"{target}.id") for name, (column, target) in FOREIGN_KEYS.items()}
    assert {(i.name, tuple(i.columns.keys()), i.unique) for i in model.indexes} == {
        (INDEX, ("workspace_id",), False),
        ("uq_runtime_sessions_running_task", ("task_id",), True),
    }


@pytest.fixture
def session_targets(identity_db, owner_graph):
    owner, workspace, _ = owner_graph
    task = Task(workspace_id=workspace.id)
    agent = AgentDefinition(workspace_id=workspace.id, owner_id=owner.id)
    identity_db.add_all([task, agent])
    identity_db.flush()
    return workspace, task, agent


def test_optional_links_and_repeat_attempts(identity_db, session_targets):
    workspace, task, agent = session_targets
    linked = {"workspace_id": workspace.id, "task_id": task.id, "agent_definition_id": agent.id}
    rows = [
        RuntimeSession(**linked),
        RuntimeSession(**linked),
        RuntimeSession(workspace_id=workspace.id),
    ]
    identity_db.add_all(rows)
    identity_db.flush()
    stored = identity_db.scalars(select(RuntimeSession)).all()
    assert {row.id for row in stored} == {row.id for row in rows}
    assert len(stored) == 3
    assert sum((row.task_id, row.agent_definition_id) == (task.id, agent.id) for row in stored) == 2
    assert sum(row.task_id is None and row.agent_definition_id is None for row in stored) == 1
    assert all(
        row.workspace_id == workspace.id and row.created_at.utcoffset() is not None
        for row in stored
    )


@pytest.mark.parametrize(
    ("column", "sqlstate"),
    [
        ("workspace_id", "23502"),
        ("task_id", "23503"),
        ("agent_definition_id", "23503"),
    ],
)
def test_required_workspace_and_fk_existence(identity_db, session_targets, column, sqlstate):
    workspace, _, _ = session_targets
    values = {"workspace_id": workspace.id, column: None if column == "workspace_id" else uuid4()}
    with pytest.raises(IntegrityError) as exc, identity_db.begin_nested():
        identity_db.add(RuntimeSession(**values))
        identity_db.flush()
    assert exc.value.orig.sqlstate == sqlstate


@pytest.mark.parametrize("target_name", ["task", "agent"])
def test_fk_preserves_references_on_delete(identity_db, session_targets, target_name):
    workspace, task, agent = session_targets
    row = RuntimeSession(workspace_id=workspace.id, task_id=task.id, agent_definition_id=agent.id)
    identity_db.add(row)
    identity_db.flush()
    with pytest.raises(IntegrityError) as exc, identity_db.begin_nested():
        identity_db.delete(task if target_name == "task" else agent)
        identity_db.flush()
    assert exc.value.orig.sqlstate == "23503"
    identity_db.refresh(row)
    assert (row.task_id, row.agent_definition_id) == (task.id, agent.id)


def test_runtime_session_access_stays_within_a24_a27_a50_and_audit():
    from app.models.audit_record import SERVICE_ATTRIBUTION

    root = Path(__file__).resolve().parents[1] / "app"
    protected = re.compile(r"\b(?:RuntimeSession|runtime_session|runtime_sessions)\b")
    catalog_labels = {
        "RuntimeSession",
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
        "subject_kind IN ('Task', 'RuntimeSession', 'Result', 'Decision')",
    }
    def exact_node(nodes, source):
        expected = ast.dump(ast.parse(source).body[0])
        matches = [node for node in nodes if ast.dump(node) == expected]
        assert len(matches) == 1, source
        return matches[0]

    def ledger_references(module, tree):
        if module == "models/spend_ledger.py":
            reservation, = [
                node for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == "SpendReservation"
            ]
            column = exact_node(reservation.body, """
runtime_session_id: Mapped[UUID] = mapped_column(
    ForeignKey("runtime_sessions.id", ondelete="RESTRICT", onupdate="RESTRICT"),
    primary_key=True,
)
""")
            return {node for node in ast.walk(column)
                    if isinstance(node, ast.Constant) and node.value == "runtime_sessions.id"}
        if module == "repositories/spend_ledger_repository.py":
            imported = exact_node(
                tree.body, "from app.models.runtime_session import RuntimeSession"
            )
            functions = [
                node for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "valid_start"
            ]
            assert len(functions) == 1
            lookup = exact_node(functions, """
def valid_start(session: Session, workspace_id: UUID, runtime_session_id: UUID) -> bool:
    require_session(session)
    return (
        session.scalar(
            select(RuntimeSession.id)
            .join(RuntimeStartTransition, RuntimeStartTransition.session_id == RuntimeSession.id)
            .where(
                RuntimeSession.id == runtime_session_id,
                RuntimeSession.workspace_id == workspace_id,
                RuntimeStartTransition.workspace_id == workspace_id,
                RuntimeStartTransition.to_phase == "running",
            )
        )
        is not None
    )
""")
            return {*ast.walk(imported), *ast.walk(lookup)}
        return set()

    def dispatch_references(module, tree):
        if module == "models/provider_dispatch.py":
            args = next(
                node for node in ast.walk(tree)
                if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "__table_args__"
                        for target in node.targets)
            )
            expected = ast.parse("""
ForeignKeyConstraint(
    ("runtime_session_id", "workspace_id"),
    ("runtime_sessions.id", "runtime_sessions.workspace_id"),
    name="fk_provider_dispatch_fences_session_workspace",
    onupdate="RESTRICT",
    ondelete="RESTRICT",
)
""", mode="eval").body
            fk, = [node for node in ast.walk(args) if ast.dump(node) == ast.dump(expected)]
            return {
                node for node in ast.walk(fk) if isinstance(node, ast.Constant)
                and node.value in {"runtime_sessions.id", "runtime_sessions.workspace_id"}
            }
        if module == "services/provider_dispatch_service.py":
            imported = exact_node(
                tree.body, "from app.models.runtime_session import RuntimeSession"
            )
            functions = {"_lock_start", "_audit"}
            typed = {
                node for func in tree.body if isinstance(func, ast.FunctionDef)
                and func.name in functions
                for node in ast.walk(func.args)
                if isinstance(node, ast.Name) and node.id == "RuntimeSession"
            }
            typed.update(
                func.returns for func in tree.body if isinstance(func, ast.FunctionDef)
                and func.name == "_lock_start" and isinstance(func.returns, ast.Name)
                and func.returns.id == "RuntimeSession"
            )
            assert len(typed) == 2
            return {*ast.walk(imported), *typed}
        return set()

    for path in root.rglob("*.py"):
        module = path.relative_to(root).as_posix()
        if module in {
            "models/runtime_session.py", "models/runtime_start.py",
            "repositories/runtime_start_repository.py", "services/runtime_start_service.py",
            "services/audit_actions.py", "services/audit_service.py",
            "services/event_service.py",  # A-50 exact subject validation only.
            "models/runtime_conclusion.py", "repositories/runtime_conclusion_repository.py",
            "services/runtime_execution_service.py", "core/authorization.py",
            "repositories/result_repository.py", "services/runtime_result_service.py",
            "repositories/result_review_repository.py", "repositories/decision_repository.py",
        }:
            continue
        tree = ast.parse(path.read_text())
        docstrings = {
            owner.body[0].value
            for owner in ast.walk(tree)
            if isinstance(owner, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and ast.get_docstring(owner) is not None
        }
        allowed_references = ledger_references(module, tree) | dispatch_references(module, tree)
        for node in ast.walk(tree):
            if node in docstrings or node in allowed_references:
                continue
            if module == "models/__init__.py":
                if (
                    isinstance(node, ast.ImportFrom)
                    and node.level == 0
                    and node.module == "app.models.runtime_session"
                    and [(a.name, a.asname) for a in node.names] == [("RuntimeSession", None)]
                ):
                    continue
                if isinstance(node, ast.alias) and (node.name, node.asname) == (
                    "RuntimeSession",
                    None,
                ):
                    continue
                if isinstance(node, ast.Constant) and node.value == "RuntimeSession":
                    continue
            if (module == "models/audit_record.py" and isinstance(node, ast.Constant)
                    and node.value == SERVICE_ATTRIBUTION):
                continue
            if module == "models/event.py" and isinstance(node, ast.Constant):
                if isinstance(node.value, str) and node.value in catalog_labels:
                    continue
            for _, value in ast.iter_fields(node):
                if isinstance(value, str):
                    assert not protected.search(value), (module, node.lineno, value)
