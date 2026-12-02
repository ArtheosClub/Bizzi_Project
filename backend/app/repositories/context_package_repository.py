"""Create-only persistence for the package writer."""

from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.context_package import ContextPackage


def add(session: Session, package: ContextPackage) -> None:
    require_session(session)
    session.add(package)
    session.flush()
