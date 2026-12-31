"""Bounded common import gate retained under record 5, not approved by A-13.
Relaxation requires explicit Owner-approved integration review.

This is a source-import gate, not a runtime sandbox: computed reflection and
arbitrary ORM construction still need explicit review. Tests are outside app.
"""

import ast
import importlib.util
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
MATRIX = {
    "app.v1_product_policy": {
        "app.v1_launcher", "app.v1_product_connection", "app.v1_migration_operator",
        "app.v1_migration_launcher",
    },
    "app.v1_product_custody": {"app.v1_launcher"},
    "app.v1_product_connection": {
        "app.v1_launcher", "app.v1_task_list_adapter", "app.v1_bootstrap_adapter",
        "app.v1_recovery_adapter",
    },
    "app.v1_task_list_adapter": {"app.v1_launcher"},
    "app.v1_launcher": set(),
    "app.v1_migration_operator": set(),
    "app.v1_migration_launcher": set(),
    "app.v1_migration_custody": {"app.v1_migration_launcher"},
    "app.v1_migration_window": {"app.v1_migration_launcher"},
    "app.v1_bootstrap_adapter": set(),
    "app.v1_recovery_adapter": set(),
    "app.services.openai_request": {"app.services.openai_adapter"},
    "app.services.openai_adapter": set(),
    "app.services.openai_transport": set(),
    "app.services.catalog_service": {"app.cli.catalog_admin"},
    "app.services.workspace_provider_config_service": {"app.cli.catalog_admin"},
    "app.services.agent_configuration_service": {"app.cli.catalog_admin"},
    "app.repositories.catalog_writer_repository": {
        "app.services.catalog_service",
        "app.services.workspace_provider_config_service",
        "app.services.agent_configuration_service",
    },
    "app.services.spend_ledger_service": {"app.services.provider_dispatch_service"},
    "app.services.provider_dispatch_service": set(),
    "app.repositories.provider_dispatch_repository": {
        "app.services.provider_dispatch_service", "app.services.audit_service",
    },
    "app.repositories.spend_ledger_repository": {"app.services.spend_ledger_service"},
    "app.core.supabase_verifier": {
        "app.cli.bootstrap_owner", "app.cli.bootstrap_recover", "app.v1_application",
        "app.v1_launcher",
    },
    "app.services.agent_definition_service": {"app.services.agent_definition_service"},
    "app.repositories.agent_definition_repository": {
        "app.services.agent_definition_service",
        "app.services.runtime_start_service",
    },
    "app.services.runtime_start_service": {"app.services.runtime_execution_service"},
    "app.services.runtime_execution_service": set(),
    "app.services.decision_service": set(),
    "app.services.task_outcome_service": {"app.services.decision_service"},
    "app.repositories.decision_repository": {
        "app.services.decision_service", "app.services.task_outcome_service",
        "app.services.audit_service",
    },
    "app.services.runtime_review_service": {"app.services.runtime_execution_service"},
    "app.core.review_witness": {
        "app.services.runtime_result_service", "app.services.runtime_review_service",
    },
    "app.repositories.result_review_repository": {
        "app.services.runtime_review_service", "app.services.audit_service",
    },
    "app.services.runtime_result_service": {"app.services.runtime_execution_service"},
    "app.repositories.result_repository": {
        "app.services.runtime_result_service", "app.services.audit_service",
    },
    "app.repositories.runtime_conclusion_repository": {
        "app.services.runtime_execution_service", "app.services.provider_dispatch_service",
    },
    "app.repositories.runtime_start_repository": {
        "app.services.runtime_start_service", "app.services.decision_service",
        "app.services.business_request_intake_service",
    },
    "app.repositories.business_request_idempotency_repository": {
        "app.services.business_request_intake_service",
    },
    "app.repositories.context_package_repository": {"app.services.context_package_service"},
    "app.repositories.synthetic_resolution_repository": {"app.services.runtime_start_service"},
    "app.repositories.context_source_repository": {
        "app.services.context_source_reader", "app.services.decision_service",
        "app.services.runtime_execution_service", "app.services.runtime_result_service",
        "app.services.runtime_review_service",
    },
    "app.services.context_package_service": {"app.services.runtime_start_service"},
    "app.services.context_source_reader": {
        "app.services.context_package_service",
        "app.services.context_assembly",
        "app.services.runtime_start_service",
    },
    "app.services.business_request_intake_service": {"app.api.business_request_intake"},
    "app.services.task_service": {
        "app.services.task_service",
        "app.services.business_request_intake_service",
    },
    "app.services.enterprise_object_service": {
        "app.services.enterprise_object_service",
        "app.services.business_request_intake_service",
        "app.services.task_service",
    },
    "app.services.event_service": {
        "app.services.event_service",
        "app.services.task_service",
        "app.services.runtime_start_service",
        "app.services.runtime_execution_service",
        "app.services.runtime_result_service",
        "app.services.task_outcome_service",
        "app.services.runtime_review_service",
        "app.services.decision_service",
    },
    "app.repositories.event_repository": {"app.services.event_service"},
    "app.repositories.task_repository": {"app.services.task_service"},
    "app.repositories.enterprise_object_repository": {"app.services.enterprise_object_service"},
}


_JOURNEY_ROUTER = "app.api.task_journey"
_TASK_VIEW = "app.services.task_view_service"
_JOURNEY_SERVICE_CALLS = {
    "app.services.runtime_execution_service": {"start_and_execute"},
    "app.services.decision_service": {"decide_for_token"},
    _TASK_VIEW: {"TaskViewService.read", "TaskViewService.list", "TaskViewService"},
}
_VIEW_READS = {
    "context_source_repository": {"read_task", "read_source", "list_tasks"},
    "decision_repository": {"decision", "history"},
    "event_repository": {"list_for_task"},
    "result_repository": {"find"},
    "result_review_repository": {"find"},
    "runtime_start_repository": {"list_for_task"},
}
for target in _JOURNEY_SERVICE_CALLS:
    MATRIX.setdefault(target, set()).add(_JOURNEY_ROUTER)
for target in _VIEW_READS:
    MATRIX[f"app.repositories.{target}"].add(_TASK_VIEW)


def _journey_reference_violations(source, *, router):
    tree = ast.parse(source)
    failures = set()
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if router and module.startswith(("app.repositories", "app.models", "sqlalchemy.orm")):
                failures.add(module)
            if router and module.startswith("app.services"):
                for name in node.names:
                    if name.asname or name.name not in _JOURNEY_SERVICE_CALLS.get(module, set()):
                        failures.add(name.name)
                    aliases[name.name] = module
            if not router and module.startswith("app.repositories"):
                for name in node.names:
                    if (
                        node.level or module != "app.repositories"
                        or name.name not in _VIEW_READS or name.asname
                    ):
                        failures.add(name.name)
        elif isinstance(node, ast.Import):
            for name in node.names:
                prefix = ("app.repositories", "app.services", "app.models", "sqlalchemy")
                if name.name.startswith(prefix):
                    failures.add(name.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if router and node.attr in {
                "query", "add", "flush", "execute", "begin", "commit", "rollback",
            }:
                failures.add(node.attr)
            if isinstance(node.value, ast.Name):
                name = node.value.id
                if (
                    router and name in aliases
                    and f"{name}.{node.attr}" not in _JOURNEY_SERVICE_CALLS[aliases[name]]
                ):
                    failures.add(node.attr)
                if not router and name in _VIEW_READS and node.attr not in _VIEW_READS[name]:
                    failures.add(node.attr)
        if (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in {"getattr", "__import__", "setattr"}
        ):
            failures.add(node.func.id)
    return failures


def test_journey_keeps_function_level_delegation():
    for path, is_router in (
        (APP / "api/task_journey.py", True), (APP / "services/task_view_service.py", False),
    ):
        assert not _journey_reference_violations(path.read_text(), router=is_router)


@pytest.mark.parametrize(("source", "router"), [
    ("from sqlalchemy.orm import Session", True),
    ("db.execute('SELECT 1')", True),
    ("from app.services.decision_service import decide_and_close", True),
    ("from app.services.runtime_execution_service import start_and_execute as go", True),
    ("import app.repositories.runtime_start_repository as repo", False),
    ("from app.repositories.decision_repository import decision", False),
    ("decision_repository.add(db, row)", False),
])
def test_journey_refuses_alternate_imports_and_writers(source, router):
    assert _journey_reference_violations(source, router=router)


def targets(source, module, *, package=False):
    """Resolve import surfaces, aliases, attribute access and literal dynamic calls."""
    tree = ast.parse(source)
    context = module if package else module.rpartition(".")[0]
    aliases = {}
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                found.add(name.name)
                aliases[name.asname or name.name.split(".")[0]] = (
                    name.name if name.asname else name.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = importlib.util.resolve_name("." * node.level + base, context)
            found.add(base)
            for name in node.names:
                target = base + "." + name.name
                found.add(target)
                aliases[name.asname or name.name] = target
                if name.name == "*":
                    # Package star imports could expose either protected child.
                    found.update(t for t in MATRIX if t.rpartition(".")[0] == base)

    def dotted(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            prefix = dotted(node.value)
            return prefix + "." + node.attr if prefix else None
        return None

    # Resolve straightforward alias assignments as well as import aliases.
    for _ in range(len(tree.body) + 1):
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                value = dotted(node.value)
                if value:
                    for target in node.targets:
                        if isinstance(target, ast.Name) and aliases.get(target.id) != value:
                            aliases[target.id] = value
                            changed = True
        if not changed:
            break
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            value = dotted(node)
            if value:
                found.add(value)
        if isinstance(node, ast.Call) and dotted(node.func) in {
            "importlib.import_module",
            "__import__",
            "builtins.__import__",
        }:
            if node.args and isinstance(node.args[0], ast.Constant):
                name = node.args[0].value
                if isinstance(name, str):
                    if name.startswith("."):
                        supplied = next(
                            (k.value for k in node.keywords if k.arg == "package"), None
                        )
                        if supplied is None and len(node.args) > 1:
                            supplied = node.args[1]
                        if isinstance(supplied, ast.Constant) and isinstance(supplied.value, str):
                            name = importlib.util.resolve_name(name, supplied.value)
                        else:
                            continue
                    found.add(name)
                    fromlist = next((k.value for k in node.keywords if k.arg == "fromlist"), None)
                    if fromlist is None and len(node.args) > 3:
                        fromlist = node.args[3]
                    if isinstance(fromlist, (ast.List, ast.Tuple)):
                        for item in fromlist.elts:
                            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                                found.add(name + "." + item.value)
    return {
        target
        for target in MATRIX
        if any(value == target or value.startswith(target + ".") for value in found)
    }


def violations(source, module, *, package=False):
    if not (module == "app" or module.startswith("app.")):
        return set()
    return {t for t in targets(source, module, package=package) if module not in MATRIX[t]}


def test_production_import_boundary_and_required_target_presence():
    for module in MATRIX:
        assert (APP.parent / (module.replace(".", "/") + ".py")).is_file(), module
    failures = []
    for path in sorted(APP.rglob("*.py")):
        parts = path.relative_to(APP.parent).with_suffix("").parts
        package = parts[-1] == "__init__"
        module = ".".join(parts[:-1] if package else parts)
        for target in sorted(violations(path.read_text(), module, package=package)):
            failures.append(f"{path.relative_to(APP.parent)} imports {target}")
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(("module", "expected"), [
    ("app.cli.bootstrap_owner", set()),
    ("app.cli.bootstrap_recover", set()),
    ("app.v1_application", set()),
    ("app.api.business_request_intake", {"app.core.supabase_verifier"}),
    ("app.services.bootstrap_service", {"app.core.supabase_verifier"}),
    ("app.v1_launcher", set()),
])
def test_supabase_verifier_incoming_imports(module, expected):
    source = "from app.core.supabase_verifier import SupabaseTokenVerifier"
    assert violations(source, module) == expected



def test_v1_product_policy_parser_boundary():
    tree = ast.parse((APP / "v1_product_policy.py").read_text())
    allowed = {
        "__future__", "collections.abc", "dataclasses", "enum", "hashlib", "hmac",
        "ipaddress", "json", "re", "typing",
    }
    assert MATRIX["app.v1_product_policy"] == {
        "app.v1_launcher", "app.v1_product_connection", "app.v1_migration_operator",
        "app.v1_migration_launcher",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name in allowed for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in allowed
        if isinstance(node, ast.Name):
            assert node.id not in {"__import__", "compile", "eval", "exec", "open"}


def test_v1_migration_operator_boundary():
    tree = ast.parse((APP / "v1_migration_operator.py").read_text())
    permitted = {
        "json": {"dumps"},
        "hashlib": {"sha256"},
        "dataclasses": {"dataclass"},
        "pathlib": {"Path"},
        "typing": {"Literal", "NoReturn"},
        "alembic.operations": {"Operations"},
        "alembic.runtime.migration": {"MigrationContext", "MigrationStep"},
        "alembic.script": {"ScriptDirectory"},
        "sqlalchemy": {"Connection", "Engine", "text"},
        "sqlalchemy.exc": {"SQLAlchemyError"},
        "app.core.errors": {"AppError"},
        "app.v1_product_policy": {"DatabaseDestination"},
    }
    assert MATRIX["app.v1_migration_operator"] == set()
    entry, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
              and node.name == "admit"]
    refusal = ast.parse("_refuse()").body[0]
    assert [ast.dump(node) for node in entry.body] == [ast.dump(refusal)]
    forbidden = {
        "__import__", "compile", "eval", "exec", "open", "getattr", "setattr",
        "environ", "run_env", "from_config", "getenv", "get_settings", "system", "popen",
        "create_engine", "import_module", "autogenerate", "autocommit_block", "stamp",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name == "json" and alias.asname is None for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in permitted
            assert all(alias.name in permitted[node.module] for alias in node.names)
        if isinstance(node, ast.Name):
            assert node.id not in forbidden
        if isinstance(node, ast.Attribute):
            assert node.attr not in forbidden
            if isinstance(node.value, ast.Name) and node.value.id == "json":
                assert node.attr in permitted["json"]


def test_v1_product_custody_boundary():
    tree = ast.parse((APP / "v1_product_custody.py").read_text())
    allowed_imports = {"__future__", "dataclasses", "os", "stat", "typing"}
    allowed_os_members = {
        "O_RDONLY", "O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK",
        "open", "fstat", "stat", "read", "close", "geteuid", "stat_result",
    }
    assert MATRIX["app.v1_product_custody"] == {"app.v1_launcher"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name in allowed_imports and alias.asname is None
                       for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in allowed_imports
            assert node.module != "os"
        if isinstance(node, ast.Name):
            assert node.id not in {
                "open", "eval", "exec", "compile", "__import__",
                "getattr", "setattr", "vars", "globals", "locals",
            }
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "os":
                assert node.attr in allowed_os_members
            assert node.attr not in {
                "environ", "getenv", "path", "realpath", "resolve", "expanduser",
                "system", "popen", "fork", "spawn", "execve", "socket", "connect",
                "debug", "info", "warning", "error", "exception", "critical", "log",
            }


def _v1_fixture_boundary(module, allowed, incoming):
    tree = ast.parse((APP / f"{module}.py").read_text())
    assert MATRIX["app." + module] == incoming
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name in allowed and alias.asname is None for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in allowed
            assert all(alias.name != "*" for alias in node.names)
            assert all(
                alias.asname is None or (
                    node.module == "app.api.health" and alias.name == "router"
                    and alias.asname == "health_router"
                ) for alias in node.names
            )
            if node.module == "app.v1_product_connection" and module == "v1_task_list_adapter":
                assert {alias.name for alias in node.names} == {
                    "ProductConnectionError", "check_connection",
                }
        elif isinstance(node, ast.Name):
            assert node.id not in {
                "__import__", "compile", "eval", "exec", "open", "getattr", "setattr",
                "get_settings", "os", "socket", "subprocess", "uvicorn",
            }
        elif isinstance(node, ast.Attribute):
            assert node.attr not in {
                "open", "getenv", "environ", "dotenv", "exec_driver_sql", "socket", "serve",
                "get_settings", "import_module", "_settings_build_values",
            }
    return tree


def _v1_static_statements(tree):
    return [
        ast.literal_eval(call.args[0])
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "text"
    ]


def _v1_called_names(tree):
    return {
        call.func.id for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
    }


def test_v1_task_list_connection_boundary():
    tree = _v1_fixture_boundary(
        "v1_product_connection",
        {"typing", "sqlalchemy", "sqlalchemy.exc", "app.core.errors", "app.v1_product_policy"},
        {
            "app.v1_launcher", "app.v1_task_list_adapter", "app.v1_bootstrap_adapter",
            "app.v1_recovery_adapter",
        },
    )
    assert _v1_static_statements(tree) == [
        "SELECT current_database(), current_user, pg_catalog.host(pg_catalog.inet_server_addr()), "
        "pg_catalog.inet_server_port(), pg_catalog.pg_is_in_recovery(), "
        "(SELECT system_identifier::text FROM pg_catalog.pg_control_system()), "
        "pg_catalog.current_setting('application_name'), pg_catalog.pg_backend_pid()",
    ]
    factories = {
        item.name: item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name in {"create_task_list_engine", "create_operation_engine"}
    }
    assert set(factories) == {"create_task_list_engine", "create_operation_engine"}
    for factory in factories.values():
        assert not any(
            isinstance(node, ast.Attribute) and node.attr in {"connect", "execute", "begin"}
            for node in ast.walk(factory)
        )


def test_v1_bootstrap_adapter_boundary():
    permitted = {
        "app.core.authentication": {"authenticate", "TokenVerifier"},
        "app.core.errors": {"AppError"},
        "app.services.audit_actions": {
            "BOOTSTRAP_ACTIONS",
            "MEMBERSHIP_BOOTSTRAP_CREATED",
            "USER_BOOTSTRAP_CREATED",
            "WORKSPACE_BOOTSTRAP_CREATED",
        },
        "app.v1_product_connection": {"ProductConnectionError", "check_connection"},
        "dataclasses": {"dataclass"},
        "json": {"dumps"},
        "sqlalchemy": {"Engine", "Connection", "text"},
        "sqlalchemy.exc": {"IntegrityError", "DBAPIError"},
        "typing": {"cast", "Protocol", "Literal", "NoReturn"},
        "uuid": {"uuid4", "UUID"},
    }
    tree = _v1_fixture_boundary("v1_bootstrap_adapter", set(permitted), set())
    functions = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    assert [ast.dump(node) for node in functions["admit"].body] == [
        ast.dump(ast.parse("_refuse()").body[0])
    ]
    assert "create_engine" not in _v1_called_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(
                alias.name == "json" and alias.asname is None for alias in node.names
            )
        if isinstance(node, ast.ImportFrom):
            assert all(alias.name in permitted[node.module] for alias in node.names)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "json":
                assert node.attr in permitted["json"]
    statements = {
        node.targets[0].id: ast.literal_eval(node.value.args[0])
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "text"
    }
    assert statements == {
        "_ACQUIRE": "SELECT pg_catalog.pg_advisory_xact_lock(424242, 1)",
        "_BEGIN": "SET TRANSACTION ISOLATION LEVEL READ COMMITTED",
        "_INSERT_AUDITS": "INSERT INTO audit_records (id, workspace_id, action, actor_id, "
        "membership_id, subject_user_id, subject_workspace_id, "
        "subject_workspace_membership_id, content) VALUES (:id, "
        ":workspace, :action, NULL, NULL, :user_subject, "
        ":workspace_subject, :membership_subject, CAST(:content AS "
        "jsonb))",
        "_INSERT_MEMBERSHIP": "INSERT INTO workspace_memberships (id, user_id, "
        "workspace_id, role) VALUES (:id, :user, :workspace, 'owner')",
        "_INSERT_USER": "INSERT INTO users (id, auth_issuer, auth_subject) VALUES (:id, "
        ":issuer, :subject)",
        "_INSERT_WORKSPACE": "INSERT INTO workspaces (id, owner_id, name) VALUES (:id, "
        ":owner, :name)",
        "_PREVIOUS_TIMEOUT": "SHOW lock_timeout",
        "_PRIOR_AUDIT": "SELECT id FROM audit_records WHERE action IN (:user_action, "
        ":workspace_action, :membership_action) LIMIT 1",
        "_PRIOR_IDENTITY": "SELECT id FROM users WHERE auth_issuer = :issuer AND "
        "auth_subject = :subject LIMIT 1",
        "_READ_AUDITS": "SELECT action, workspace_id, actor_id, membership_id, "
        "subject_user_id, subject_workspace_id, "
        "subject_workspace_membership_id, content, created_at FROM "
        "audit_records WHERE action IN (:user_action, :workspace_action, "
        ":membership_action) LIMIT 4",
        "_READ_MEMBERSHIPS": "SELECT id, user_id, workspace_id, role FROM "
        "workspace_memberships LIMIT 2",
        "_READ_USERS": "SELECT id, auth_issuer, auth_subject, deactivated_at FROM users "
        "LIMIT 2",
        "_READ_WORKSPACES": "SELECT id, name, owner_id FROM workspaces LIMIT 2",
        "_RESTORE_TIMEOUT": "SELECT pg_catalog.set_config('lock_timeout', :previous, true)",
        "_SCOPE_STATE": "SELECT pg_catalog.current_schema(), "
        "pg_catalog.current_schemas(true), "
        "pg_catalog.pg_my_temp_schema()::bigint, "
        "pg_catalog.current_database(), current_user",
        "_SET_PATH": "SELECT pg_catalog.set_config('search_path', pg_catalog.format('%I, "
        "pg_temp', CAST(:schema AS text)), true)",
        "_SET_TIMEOUT": "SET LOCAL lock_timeout = '2s'",
    }
    assert len(_v1_static_statements(tree)) == len(statements)
    executions = [
        call
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "execute"
    ]
    assert all(
        call.args and isinstance(call.args[0], ast.Name) and not call.keywords
        for call in executions
    )
    assert sorted(call.args[0].id for call in executions) == sorted(statements)
    probes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "check_connection"
    ]
    (probe,) = probes
    assert probe in ast.walk(functions["_bootstrap_transaction"])
    assert [ast.unparse(arg) for arg in probe.args] == ["connection", "manifest"]
    assert {kw.arg: ast.literal_eval(kw.value) for kw in probe.keywords} == {
        "operation": "bootstrap"
    }


def test_v1_recovery_adapter_boundary():
    permitted = {
        "app.core.authentication": {"authenticate", "TokenVerifier"},
        "app.core.errors": {"AppError"},
        "app.services.audit_actions": {
            "BOOTSTRAP_ACTIONS",
            "MEMBERSHIP_BOOTSTRAP_CREATED",
            "USER_BOOTSTRAP_CREATED",
            "WORKSPACE_BOOTSTRAP_CREATED",
        },
        "app.v1_product_connection": {"ProductConnectionError", "check_connection"},
        "dataclasses": {"dataclass"},
        "sqlalchemy": {"Engine", "Connection", "text"},
        "typing": {"Literal", "NoReturn"},
        "uuid": {"UUID"},
    }
    tree = _v1_fixture_boundary("v1_recovery_adapter", set(permitted), set())
    functions = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    assert [ast.dump(node) for node in functions["admit"].body] == [
        ast.dump(ast.parse("_refuse()").body[0])
    ]
    assert "create_engine" not in _v1_called_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(
                alias.name == "json" and alias.asname is None for alias in node.names
            )
        if isinstance(node, ast.ImportFrom):
            assert all(alias.name in permitted[node.module] for alias in node.names)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "json":
                assert node.attr in permitted["json"]
    statements = {
        node.targets[0].id: ast.literal_eval(node.value.args[0])
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "text"
    }
    assert statements == {
        "_BEGIN": "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY",
        "_READ_AUDITS": "SELECT action, workspace_id, actor_id, membership_id, "
        "subject_user_id, subject_workspace_id, "
        "subject_workspace_membership_id, content FROM audit_records WHERE "
        "action IN (:user_action, :workspace_action, :membership_action) "
        "LIMIT 4",
        "_READ_MEMBERSHIPS": "SELECT id, user_id, workspace_id, role FROM "
        "workspace_memberships LIMIT 2",
        "_READ_USERS": "SELECT id, auth_issuer, auth_subject, deactivated_at FROM users "
        "LIMIT 2",
        "_READ_WORKSPACES": "SELECT id, name, owner_id FROM workspaces LIMIT 2",
        "_SCOPE_STATE": "SELECT pg_catalog.current_schema(), "
        "pg_catalog.current_schemas(true), "
        "pg_catalog.pg_my_temp_schema()::bigint, "
        "pg_catalog.current_database(), current_user",
        "_SET_PATH": "SELECT pg_catalog.set_config('search_path', pg_catalog.format('%I, "
        "pg_temp', CAST(:schema AS text)), true)",
    }
    assert len(_v1_static_statements(tree)) == len(statements)
    executions = [
        call
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "execute"
    ]
    assert all(
        call.args and isinstance(call.args[0], ast.Name) and not call.keywords
        for call in executions
    )
    assert sorted(call.args[0].id for call in executions) == sorted(statements)
    probes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "check_connection"
    ]
    (probe,) = probes
    assert probe in ast.walk(functions["_read_snapshot"])
    assert [ast.unparse(arg) for arg in probe.args] == ["connection", "manifest"]
    assert {kw.arg: ast.literal_eval(kw.value) for kw in probe.keywords} == {
        "operation": "recovery"
    }


def test_v1_task_list_adapter_boundary():
    tree = _v1_fixture_boundary(
        "v1_task_list_adapter",
        {
            "base64", "json", "re", "datetime", "uuid", "sqlalchemy", "sqlalchemy.exc",
            "app.core.actor_context", "app.core.authentication", "app.core.authorization",
            "app.core.errors", "app.schemas.task_journey", "app.v1_product_connection",
        },
        {"app.v1_launcher"},
    )
    assert "create_engine" not in _v1_called_names(tree)
    assert _v1_static_statements(tree) == [
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY",
        "SELECT id, deactivated_at FROM public.users WHERE auth_issuer = :issuer "
        "AND auth_subject = :subject",
        "SELECT m.id AS membership_id, m.user_id AS member_id, m.workspace_id, m.role, "
        "w.owner_id AS workspace_owner_id FROM public.workspace_memberships AS m "
        "JOIN public.workspaces AS w ON w.id = m.workspace_id WHERE m.user_id = :user_id LIMIT 2",
        "SELECT id, phase, created_at FROM public.tasks WHERE workspace_id = :workspace_id "
        "ORDER BY created_at DESC, id ASC LIMIT :limit_plus_one",
        "SELECT id, phase, created_at FROM public.tasks WHERE workspace_id = :workspace_id "
        "AND (created_at < :c OR (created_at = :c AND id > :i)) "
        "ORDER BY created_at DESC, id ASC LIMIT :limit_plus_one",
    ]

    executions = [
        call for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == "execute"
    ]
    assert all(
        call.args and isinstance(call.args[0], ast.Name) and not call.keywords
        for call in executions
    )
    assert {call.args[0].id: len(call.args) for call in executions} == {
        "_SET_TRANSACTION": 1, "_READ_IDENTITY": 2, "_READ_MEMBERSHIP": 2, "statement": 2,
    }
    assert len(executions) == 4
    page_statements = [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "statement" for target in node.targets
        )
    ]
    assert all(isinstance(value, ast.Name) for value in page_statements)
    assert [value.id for value in page_statements] == ["_FIRST_PAGE", "_NEXT_PAGE"]


def test_v1_task_list_launcher_boundary():
    tree = _v1_fixture_boundary(
        "v1_launcher",
        {
            "dataclasses", "pathlib", "re", "typing", "fastapi", "fastapi.exceptions", "sqlalchemy",
            "app.api.health", "app.core.authentication", "app.core.config", "app.core.errors",
            "app.core.request_context", "app.core.supabase_verifier", "app.schemas.task_journey",
            "app.v1_product_policy", "app.v1_product_custody", "app.v1_product_connection",
            "app.v1_task_list_adapter",
        },
        set(),
    )
    functions = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
    }
    assert len(functions["admit"].body) == 1
    assert isinstance(functions["admit"].body[0], ast.Raise)
    assert _v1_called_names(functions["admit"]) == {"LaunchRefused"}
    assembly_calls = {"create_task_list_engine", "parse_manifest", "read_credential",
                      "SupabaseTokenVerifier", "_Admission"}
    assert assembly_calls <= _v1_called_names(functions["_assemble_fixture"])
    assert all(
        not (assembly_calls & _v1_called_names(node))
        for name, node in functions.items() if name != "_assemble_fixture"
    )
    assert "Settings" not in _v1_called_names(tree)
    settings_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        and node.value.id == "Settings"
    ]
    assert [node.attr for node in settings_calls] == ["model_construct"]
    assert settings_calls[0] in ast.walk(functions["_assemble_fixture"])
    assert not _v1_static_statements(tree)


def test_v1_factory_selects_only_the_existing_list_handler():
    tree = ast.parse((APP / "v1_application.py").read_text())
    refs = [
        (node.level, [(alias.name, alias.asname) for alias in node.names])
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "app.api.task_journey"
    ]
    assert refs == [(0, [("list_tasks", None)])]
    router_mounts = [
        call
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == "include_router"
    ]
    mount, = router_mounts
    assert [ast.unparse(arg) for arg in mount.args] == ["health_router"] and not mount.keywords
    route_registrations = [
        call
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == "add_api_route"
    ]
    registration, = route_registrations
    assert [ast.unparse(arg) for arg in registration.args] == ["'/tasks'", "list_tasks"]
    assert {kw.arg: ast.unparse(kw.value) for kw in registration.keywords} == {
        "methods": "['GET']", "response_model": "TaskListPage",
    }


def test_v1_recovery_reads_only_bootstrap_models_and_actions():
    tree = ast.parse((APP / "cli/bootstrap_recover.py").read_text())
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    models, = [node for node in imports if (node.module or "").startswith("app.models")]
    assert models.level == 0 and models.module == "app.models"
    assert {(alias.name, alias.asname) for alias in models.names} == {
        ("AuditRecord", None), ("User", None), ("Workspace", None), ("WorkspaceMembership", None),
    }
    services, = [node for node in imports if (node.module or "").startswith("app.services")]
    assert services.level == 0 and services.module == "app.services.audit_actions"
    assert {(alias.name, alias.asname) for alias in services.names} == {
        ("BOOTSTRAP_ACTIONS", None), ("USER_BOOTSTRAP_CREATED", None),
        ("WORKSPACE_BOOTSTRAP_CREATED", None), ("MEMBERSHIP_BOOTSTRAP_CREATED", None),
    }
    assert not any((node.module or "").startswith("app.repositories") for node in imports)
    assert not any(
        alias.name.startswith(("app.models", "app.services", "app.repositories"))
        for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names
    )
    sqlalchemy, = [node for node in imports if node.module == "sqlalchemy"]
    assert {(alias.name, alias.asname) for alias in sqlalchemy.names} == {
        ("Engine", None), ("select", None), ("text", None),
    }
    sql_literals = [
        ast.literal_eval(node.args[0])
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "text"
    ]
    assert sql_literals == ["SET TRANSACTION READ ONLY"]
    writes = {"add", "add_all", "flush", "delete", "merge", "commit", "bulk_insert_mappings"}
    assert not any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr in writes for node in ast.walk(tree)
    )


@pytest.mark.parametrize(("caller", "target", "allowed"), [
    ("app.services.openai_adapter", "openai_request", True),
    ("app.services.runtime_execution_service", "openai_request", False),
    ("app.services.runtime_execution_service", "openai_adapter", False),
    ("app.api.task_journey", "openai_request", False),
    ("app.api.task_journey", "openai_adapter", False),
])
def test_d2_3_offline_imports(caller, target, allowed):
    source = f"from app.services import {target}"
    assert violations(source, caller) == (set() if allowed else {f"app.services.{target}"})


def test_supabase_verifier_outgoing_imports():
    tree = ast.parse((APP / "core/supabase_verifier.py").read_text())
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imports.update(f"{node.module}.{alias.name}" for alias in node.names)
    assert imports == {
        "base64", "binascii", "hashlib", "json", "os", "re", "stat", "time",
        "__future__.annotations", "collections.abc.Callable", "dataclasses.dataclass",
        "pathlib.Path", "typing.TYPE_CHECKING",
        "urllib.parse.urlsplit", "cryptography.hazmat.primitives.asymmetric.ec",
        "jwt.api_jws.decode_complete", "jwt.exceptions.InvalidTokenError",
        "app.core.authentication.VerifiedIdentity", "app.core.config.Settings",
        "app.core.errors.UnauthenticatedError",
    }


@pytest.mark.parametrize("pair", ["task", "enterprise_object"])
def test_allowed_own_service_repository_and_external_tests(pair):
    source = f"from app.repositories import {pair}_repository as repository"
    assert not violations(source, f"app.services.{pair}_service")
    assert not violations(source, "tests.consumer")
    assert not violations(f"import app.services.{pair}_service", "tests.consumer")
    assert violations(source, "app.services.unrelated")
    other = "task" if pair == "enterprise_object" else "enterprise_object"
    assert violations(source, f"app.services.{other}_service")


@pytest.mark.parametrize(
    "source,module,package",
    [
        ("import app.services.task_service as s", "app.consumer", False),
        ("from app.services.task_service import TaskService as S", "app.consumer", False),
        ("from app.services import task_service", "app.consumer", False),
        ("from . import task_service", "app.services.consumer", False),
        ("from .task_service import TaskService", "app.services", True),
        ("from ..repositories import task_repository", "app.services.consumer", False),
        ("from app.repositories.task_repository import add", "app.consumer", False),
        ("from app.repositories.task_repository import get_by_id", "app.consumer", False),
        ("import app.repositories as r\nr.task_repository.add()", "app.consumer", False),
        ("import app.services as s\nx = s\nx.task_service", "app.consumer", False),
        (
            'import importlib as i\ni.import_module("app.services.task_service")',
            "app.consumer",
            False,
        ),
        (
            'from importlib import import_module as load\nload("app.repositories.task_repository")',
            "app.consumer",
            False,
        ),
        (
            'from importlib import import_module\nimport_module(".task_service", "app.services")',
            "app.consumer",
            False,
        ),
        ('__import__("app.repositories", fromlist=["task_repository"])', "app.consumer", False),
        ('import builtins as b\nb.__import__("app.services.task_service")', "app.consumer", False),
        ("from app.services import *", "app.consumer", False),
    ],
)
def test_forbidden_import_forms(source, module, package):
    assert violations(source, module, package=package)
    # Apply every fixture equally to the existing EnterpriseObject pair.
    assert violations(source.replace("task", "enterprise_object"), module, package=package)


@pytest.mark.parametrize(
    "source,module,package",
    [
        (
            "from app.services.agent_definition_service import create_agent_definition as create",
            "app.api.consumer",
            False,
        ),
        ("from . import agent_definition_service as writer", "app.services", True),
        (
            "import app.services as s\n"
            "register(s.agent_definition_service.create_agent_definition)",
            "app.main",
            False,
        ),
    ],
)
def test_a19_forbids_product_import_call_and_reexport(source, module, package):
    assert violations(source, module, package=package) == {
        "app.services.agent_definition_service"
    }


def test_intake_has_exact_owner_and_no_direct_domain_mutation():
    path = APP / "services/business_request_intake_service.py"
    tree = ast.parse(path.read_text())
    imported = targets(path.read_text(), "app.services.business_request_intake_service")
    assert imported == {
        "app.services.task_service", "app.services.enterprise_object_service",
        "app.repositories.runtime_start_repository",
        "app.repositories.business_request_idempotency_repository",
    }
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    ]
    for call in calls:
        assert call.func.attr not in {
            "close",
            "add",
            "flush",
            "archive",
            "unarchive",
            "get_by_id",
            "list_by_workspace",
        }
    primitive_calls = [
        (call.func.value.id, call.func.attr)
        for call in calls
        if isinstance(call.func.value, ast.Name)
        and call.func.value.id in {"TaskService", "EnterpriseObjectService"}
    ]
    assert sorted(primitive_calls) == [
        ("EnterpriseObjectService", "create_for_intake"),
        ("TaskService", "create_for_intake"),
    ]
    assert not any(
        isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) for t in node.targets)
        for node in ast.walk(tree)
    )
    locations = {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
    }

    def statements(function):
        return sorted(
            (call for call in ast.walk(function) if isinstance(call, ast.Call)),
            key=lambda call: (call.lineno, call.col_offset),
        )

    def member(call):
        return ast.unparse(call.func)

    writer = locations["create_and_record"]
    assert {
        (name, member(call))
        for name, function in locations.items()
        for call in statements(function)
        if isinstance(call.func, ast.Attribute)
        and call.func.attr in {"begin", "commit", "rollback", "execute", "scalar"}
    } == {
        ("create_and_record", "db.commit"), ("create_and_record", "db.rollback"),
        ("create_and_record", "db.scalar"),
        ("authorize_intake_for_token", "db.begin"),
        ("authorize_intake_for_token", "db.execute"),
        ("_resolve", "db.begin"), ("_resolve", "db.execute"),
    }
    locks = {
        "runtime_start_repository.try_key", "runtime_start_repository.wait_key",
        "lock_for_runtime_configuration", "runtime_start_repository.lock_authority",
    }
    assert [
        (name, member(call))
        for name, function in locations.items()
        for call in statements(function)
        if member(call).startswith("runtime_start_repository.") or member(call) in locks
    ] == [
        ("create_and_record", "runtime_start_repository.try_key"),
        ("create_and_record", "runtime_start_repository.wait_key"),
        ("create_and_record", "lock_for_runtime_configuration"),
        ("create_and_record", "runtime_start_repository.lock_authority"),
    ]
    assert [
        (alias.name, alias.asname)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module == "app.repositories.workspace_repository"
        for alias in node.names
    ] == [("lock_for_runtime_configuration", None)]
    with_writer = next(node for node in ast.walk(writer) if isinstance(node, ast.With))
    assert ast.unparse(with_writer.body[0]) == "require_session(db)"
    assert locks <= {member(call) for call in statements(with_writer)}
    for name in ("_lookup", "_insert"):
        assert ast.unparse(locations[name].body[0]) == "require_session(session)"
    for name in ("authorize_intake_for_token", "_resolve"):
        assert [
            ast.unparse(call.args[0])
            for call in statements(locations[name])
            if member(call) == "db.execute"
        ] == ["text('SET TRANSACTION READ ONLY')"]
    assert "'READ COMMITTED'" in ast.unparse(writer)
    assert "'REPEATABLE READ'" in ast.unparse(locations["_resolve"])
    # Router imports neither primitive nor protected repository.
    router_source = (APP / "api/business_request_intake.py").read_text()
    assert targets(router_source, "app.api.business_request_intake") == {
        "app.services.business_request_intake_service"
    }
    assert {
        alias.name
        for node in ast.walk(ast.parse(router_source))
        if isinstance(node, ast.ImportFrom)
        and node.module == "app.services.business_request_intake_service"
        for alias in node.names
    } == {"IntakeState", "authorize_intake_for_token", "create_and_record"}


def test_intake_matrix_does_not_admit_direct_repositories():
    consumer = "app.services.business_request_intake_service"
    for pair in ("task", "enterprise_object"):
        assert not violations(f"from app.services.{pair}_service import X", consumer)
        assert violations(f"from app.repositories import {pair}_repository", consumer)


def test_public_actor_helper_and_no_private_imports():
    from app.services.audit_service import validate_actor

    assert callable(validate_actor)
    for relative in (
        "services/task_service.py",
        "services/enterprise_object_service.py",
        "services/audit_service.py",
    ):
        tree = ast.parse((APP / relative).read_text())
        assert not any(
            isinstance(node, ast.Name) and node.id == "_validate_actor" for node in ast.walk(tree)
        )
        assert not any(
            isinstance(node, ast.ImportFrom)
            and any(alias.name == "_validate_actor" for alias in node.names)
            for node in ast.walk(tree)
        )


def test_a20_guards_link_creation_and_proof_construction():
    sites = {"create_for_intake": [], "FreshBusinessRequest": [], "claim": []}
    imported = []
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "FreshBusinessRequest":
                    sites[node.func.id].append(path.relative_to(APP).as_posix())
            if isinstance(node, ast.Attribute) and node.attr in {"create_for_intake", "claim"}:
                sites[node.attr].append(path.relative_to(APP).as_posix())
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == "app.services.enterprise_object_service"
                and path.name == "task_service.py"
            ):
                imported.extend((alias.name, alias.asname) for alias in node.names)
    assert sites == {
        "create_for_intake": ["services/business_request_intake_service.py"] * 2,
        "FreshBusinessRequest": ["services/enterprise_object_service.py"],
        "claim": ["services/task_service.py"],
    }
    assert imported == [("FreshBusinessRequest", None)]


def test_review_write_and_witness_issuer_are_confined():
    calls = {"_issue": [], "_review_result": []}
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in calls:
                    calls[node.func.id].append(path.relative_to(APP).as_posix())
    assert calls == {
        "_issue": ["services/runtime_result_service.py"],
        "_review_result": ["services/runtime_execution_service.py"],
    }
    source = (APP / "repositories/result_review_repository.py").read_text()
    functions = {node.name for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
    assert functions == {"source", "source_facts", "find", "add"}


def test_decision_and_task_history_have_only_admitted_write_paths():
    writes = []
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                if node.attr == "phase" and isinstance(node.value, ast.Name):
                    if node.value.id == "task":
                        writes.append(path.relative_to(APP).as_posix())
    assert writes == ["services/task_outcome_service.py"]
    module = APP / "repositories/decision_repository.py"
    tree = ast.parse(module.read_text())
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert functions == {
        "find_key", "for_result", "decision", "outcome_for_decision", "task", "history",
        "basis", "attempts", "add",
    }


@pytest.mark.parametrize("caller", [
    "app.services.runtime_execution_service",
    "app.services.openai_adapter",
    "app.api.task_journey",
    "app.services.provider_dispatch_service",
])
def test_d2_4a_transport_has_no_application_importers(caller):
    source = "from app.services import openai_transport"
    assert violations(source, caller) == {"app.services.openai_transport"}

def test_dispatch_member_and_import_boundaries():
    dispatch = "app.services.provider_dispatch_service"
    audit = "app.services.audit_service"
    expected = {
        ("runtime_conclusion_repository", dispatch, "_lock_start"): {"lock_runtime", "bound_start"},
        ("provider_dispatch_repository", audit, "_validate_dispatch_audit"): {"lock_fence"},
    }
    observed = {}
    audit_readers = set()
    for path in sorted(APP.rglob("*.py")):
        module = "app." + ".".join(path.relative_to(APP).with_suffix("").parts)
        tree = ast.parse(path.read_text())
        tracked = {
            alias.asname or alias.name: alias.name.rsplit(".", 1)[-1]
            for node in tree.body if isinstance(node, ast.Import)
            for alias in node.names if alias.name.startswith("app.repositories.")
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for call in ast.walk(node):
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                    continue
                owner = call.func.value
                if isinstance(owner, ast.Name) and call.func.attr == "dispatch_facts":
                    audit_readers.add((module, node.name, owner.id))
                if not isinstance(owner, ast.Name) or owner.id not in tracked:
                    continue
                target = tracked[owner.id]
                if (target, module) in {
                    ("runtime_conclusion_repository", dispatch),
                    ("provider_dispatch_repository", audit),
                }:
                    observed.setdefault((target, module, node.name), set()).add(call.func.attr)
    assert observed == expected
    assert audit_readers == {(dispatch, "inspect", "AuditService")}
    assert MATRIX["app.services.provider_dispatch_service"] == set()
    assert MATRIX["app.repositories.provider_dispatch_repository"] == {dispatch, audit}
    assert MATRIX["app.repositories.runtime_conclusion_repository"] == {
        "app.services.runtime_execution_service", dispatch,
    }


def test_v1_migration_launcher_boundary():
    tree = ast.parse((APP / "v1_migration_launcher.py").read_text())
    assert MATRIX["app.v1_migration_launcher"] == set()
    named = {node.module: {alias.name for alias in node.names}
             for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert named == {
        "app.v1_product_policy": {"DatabaseDestination"},
        "app.v1_migration_custody": {"read_migrator_secret"},
        "app.v1_migration_window": {"run_window_once", "_WorkerOutcome", "_WindowOutcome"},
    }
    assert {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
            for alias in node.names} == {
        "ast", "hashlib", "json", "logging", "math", "os", "re", "time", "types",
        "typing", "psycopg", "sqlalchemy",
    }
    public = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)
              and not node.name.startswith("_")}
    assert set(public) == {"admit"}
    refusal = ast.parse('raise RuntimeError("P5_ADMISSION_BLOCKED")').body[0]
    assert [ast.dump(node) for node in public["admit"].body[1:]] == [ast.dump(refusal)]
    assert not any(isinstance(node, ast.Attribute) and node.attr in {"getenv", "argv"}
                   for node in ast.walk(tree))


def test_v1_migration_custody_boundary():
    tree = ast.parse((APP / "v1_migration_custody.py").read_text())
    assert MATRIX["app.v1_migration_custody"] == {"app.v1_migration_launcher"}
    assert not any(isinstance(node, ast.ImportFrom) for node in ast.walk(tree))
    assert {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
            for alias in node.names} == {"os", "stat", "typing"}
    assert {node.name for node in tree.body if isinstance(node, ast.FunctionDef)
            and not node.name.startswith("_")} == {"read_migrator_secret"}
    paths = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
             and isinstance(node.value, str) and node.value.startswith("/")}
    assert paths == {"/"}


def test_v1_migration_window_boundary():
    tree = ast.parse((APP / "v1_migration_window.py").read_text(), feature_version=(3, 9))
    assert MATRIX["app.v1_migration_window"] == {"app.v1_migration_launcher"}
    typed = {node.name for node in tree.body if isinstance(node, ast.ClassDef)
             and any(isinstance(base, ast.Attribute) and base.attr == "NamedTuple"
                     for base in node.bases)}
    assert typed == {"_WorkerOutcome", "_WindowOutcome"}
    assert {node.module: {alias.name for alias in node.names}
            for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)} == {
        "__future__": {"annotations"},
    }
    assert {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
            for alias in node.names} == {"os", "time", "typing"}
    assert {node.name for node in tree.body if isinstance(node, ast.FunctionDef)
            and not node.name.startswith("_")} == {"run_window_once"}
    assert not any(isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and ("GRANT " in node.value or "ALTER ROLE " in node.value)
                   for node in ast.walk(tree))
