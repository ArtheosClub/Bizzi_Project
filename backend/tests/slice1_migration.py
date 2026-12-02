"""Transactional migration helper shared with the historical revision tests."""

from pathlib import Path

from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[1]


def migrate_slice1(connection, *, upgrade=False):
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp25_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp23_01" if upgrade else "wp25_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp25_01" if upgrade else "wp23_01"),)
