"""Code-only administrative wrappers, exercised only by admitted synthetic tests."""

from functools import partial

from sqlalchemy import Engine

from app.core.authentication import RejectingTokenVerifier, TokenVerifier
from app.core.preproduction_guard import ExecutionPolicy
from app.services.agent_configuration_service import AgentConfigurationService
from app.services.catalog_service import CatalogService
from app.services.workspace_provider_config_service import WorkspaceProviderConfigService


class CatalogAdmin:
    def __init__(
        self,
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier | None = None,
    ) -> None:
        admitted = verifier if verifier is not None else RejectingTokenVerifier()
        self.create_provider = partial(CatalogService.create_provider, engine, policy, admitted)
        self.create_model = partial(CatalogService.create_model, engine, policy, admitted)
        self.configure = partial(WorkspaceProviderConfigService.configure, engine, policy, admitted)
        self.enable = partial(WorkspaceProviderConfigService.enable, engine, policy, admitted)
        self.disable = partial(WorkspaceProviderConfigService.disable, engine, policy, admitted)
        self.bind = partial(AgentConfigurationService.bind, engine, policy, admitted)
        self.replace_model = partial(
            AgentConfigurationService.replace_model, engine, policy, admitted
        )
