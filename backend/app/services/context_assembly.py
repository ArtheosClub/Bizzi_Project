"""WP25 assembly of the closed C2-1 allowlist from the admitted reader."""

from app.services.context_source_reader import ContextSource


def assemble(source: ContextSource) -> tuple[dict[str, object], tuple[str, ...]]:
    task_id = str(source.task_id)
    source_id = str(source.source_id)
    request: dict[str, object] = {"problem_statement": source.problem_statement}
    optional = {
        "business_area": source.business_area,
        "urgency": source.urgency,
        "desired_outcome": source.desired_outcome,
        "known_constraints": source.known_constraints,
        "approval_required": source.approval_required,
    }
    request.update({name: value for name, value in optional.items() if value is not None})
    return (
        {
            "task": {"id": task_id, "phase": source.task_phase},
            "source": {
                "id": source_id,
                "type": source.source_kind,
                "creation_provenance": source.created_at.isoformat(),
                "request": request,
            },
        },
        tuple(request),
    )
