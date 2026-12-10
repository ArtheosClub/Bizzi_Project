"""Transactional migration helper shared with the historical revision tests."""

from pathlib import Path

from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[1]


def migrate_v2_intake(connection, *, upgrade=False):
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp23_02")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp31_01" if upgrade else "wp23_02"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp23_02" if upgrade else "wp31_01"),)


def migrate_d2_4b(connection, *, upgrade=False):
    if not upgrade and MigrationContext.configure(connection).get_current_heads() == ("wp23_02",):
        migrate_v2_intake(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp31_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp30_02" if upgrade else "wp31_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp31_01" if upgrade else "wp30_02"),)


def migrate_d2_2(connection, *, upgrade=False):
    if not upgrade and MigrationContext.configure(connection).get_current_heads() in (
        ("wp31_01",), ("wp23_02",),
    ):
        migrate_d2_4b(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp30_02")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp30_01" if upgrade else "wp30_02"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp30_02" if upgrade else "wp30_01"),)


def migrate_d2_1(connection, *, upgrade=False):
    if not upgrade and MigrationContext.configure(connection).get_current_heads() in (
        ("wp30_02",), ("wp31_01",), ("wp23_02",),
    ):
        migrate_d2_2(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp30_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp29_01" if upgrade else "wp30_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp30_01" if upgrade else "wp29_01"),)


def migrate_slice3b(connection, *, upgrade=False):
    if not upgrade:
        if MigrationContext.configure(connection).get_current_heads() in (
            ("wp30_02",), ("wp31_01",), ("wp23_02",),
        ):
            migrate_d2_2(connection)
        if MigrationContext.configure(connection).get_current_heads() == ("wp30_01",):
            migrate_d2_1(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp29_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp28_02" if upgrade else "wp29_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp29_01" if upgrade else "wp28_02"),)
    if upgrade:
        # The historical round trips finish here and may commit their final schema.
        migrate_d2_1(connection, upgrade=True)
        migrate_d2_2(connection, upgrade=True)
        migrate_d2_4b(connection, upgrade=True)
        migrate_v2_intake(connection, upgrade=True)


def migrate_slice3a(connection, *, upgrade=False):
    if not upgrade and MigrationContext.configure(connection).get_current_heads() in (
        ("wp29_01",), ("wp30_01",), ("wp30_02",), ("wp31_01",), ("wp23_02",),
    ):
        migrate_slice3b(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp28_02")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp28_01" if upgrade else "wp28_02"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp28_02" if upgrade else "wp28_01"),)


def migrate_slice2b(connection, *, upgrade=False):
    if not upgrade and MigrationContext.configure(connection).get_current_heads() in (
        ("wp28_02",),
        ("wp29_01",),
        ("wp30_01",), ("wp30_02",), ("wp31_01",), ("wp23_02",),
    ):
        migrate_slice3a(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp28_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp27_01" if upgrade else "wp28_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp28_01" if upgrade else "wp27_01"),)


def migrate_slice2a(connection, *, upgrade=False):
    heads = MigrationContext.configure(connection).get_current_heads()
    if not upgrade and heads in (
        ("wp28_01",), ("wp28_02",), ("wp29_01",), ("wp30_01",),
        ("wp30_02",), ("wp31_01",), ("wp23_02",),
    ):
        migrate_slice2b(connection)
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    revision = script.get_revision("wp27_01")
    assert revision is not None
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp25_01" if upgrade else "wp27_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp27_01" if upgrade else "wp25_01"),)


def migrate_slice1(connection, *, upgrade=False):
    heads = MigrationContext.configure(connection).get_current_heads()
    if not upgrade and heads in (
        ("wp27_01",), ("wp28_01",), ("wp28_02",), ("wp29_01",),
        ("wp30_01",), ("wp30_02",), ("wp31_01",), ("wp23_02",),
    ):
        migrate_slice2a(connection)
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
