"""Single deterministic WP26 adapter for the admitted synthetic lane."""

from app.services.runtime_adapter import AdapterReply

FIXTURE_IDENTITY = (
    "synthetic_deterministic",
    "fixture-deterministic",
    "fixture-process-analysis",
    "1",
)


def respond(
    adapter_input: dict[str, str | bool], selector: tuple[str, str, str, str]
) -> AdapterReply:
    """Report the fixture's own identity, independently of the expected selector."""
    return AdapterReply(
        FIXTURE_IDENTITY,
        {
            "normalized_problem_statement": adapter_input["problem_statement"],
            "observed_symptoms": [str(adapter_input["problem_statement"])[:500]],
            "likely_root_cause": "Synthetic fixture: cause unverified",
            "proposed_future_state": "Validate process inputs against the recorded request",
            "recommended_first_action": "Review the captured problem statement",
            "expected_benefit": "A reproducible, traceable assessment",
            "assumptions": ["The captured problem statement is the available evidence"],
            "risks_and_dependencies": ["The synthetic run has no independent process observations"],
            "confidence": "low",
            "approval_required": True,
        },
    )
