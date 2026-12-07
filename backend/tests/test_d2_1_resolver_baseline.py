from hashlib import sha256
from pathlib import Path

from sqlalchemy import delete, update

from app.models import Provider, WorkspaceProviderConfiguration
from app.repositories import synthetic_resolution_repository as resolver
from tests.test_slice1_runtime_start import scenario  # noqa: F401


def test_resolver_bytes_and_synthetic_path(scenario):  # noqa: F811
    _, sessions, fixture, _, _ = scenario
    expected = "8a5dc953849d6f96fd7a2a26af51cc83c4667465df6385dfa51791437eda5d6a"
    assert sha256(Path(resolver.__file__).read_bytes()).hexdigest() == expected
    with sessions.begin() as db:
        match = resolver.resolve(db, fixture.actor.workspace_id, fixture.definition_id)
        assert match == ("synthetic_no_call", "synthetic-provider", "synthetic-model", "1")


def test_catalogued_real_kind_stays_unresolvable(scenario):  # noqa: F811
    _, sessions, fixture, _, _ = scenario
    with sessions.begin() as db:
        db.execute(
            delete(WorkspaceProviderConfiguration).where(
                WorkspaceProviderConfiguration.workspace_id == fixture.actor.workspace_id
            )
        )
        db.execute(
            update(Provider)
            .where(Provider.id == fixture.provider_id)
            .values(kind="openai_responses")
        )
        db.add(
            WorkspaceProviderConfiguration(
                workspace_id=fixture.actor.workspace_id,
                provider_id=fixture.provider_id,
                provider_kind="openai_responses",
                enabled=True,
            )
        )
        db.flush()
        assert resolver.resolve(db, fixture.actor.workspace_id, fixture.definition_id) is None
