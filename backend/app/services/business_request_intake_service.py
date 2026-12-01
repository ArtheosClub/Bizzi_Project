"""A-20 pair creation. The endpoint alone owns the transaction."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.schemas.business_request_intake import BusinessRequestInput
from app.services.enterprise_object_service import EnterpriseObjectService
from app.services.task_service import TaskService


class BusinessRequestIntakeService:
    @staticmethod
    def create(
        db: Session, *, actor_context: ActorContext, content: BusinessRequestInput
    ) -> UUID:
        source = EnterpriseObjectService.create_for_intake(
            db, actor_context=actor_context, content=content
        )
        return TaskService.create_for_intake(db, actor_context=actor_context, source=source)
