"""Parallel ADK execution and collection, isolated from specialist definitions.

ParallelAgent is deprecated in ADK. If it is removed, only this module and
agent.py need to change; the specialist agents and schemas stay as they are.
"""

from typing import Any

from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import BaseModel, ValidationError

from .agent import error_key, parallel_reviewers
from .schemas import (
    AgentError,
    AgentResult,
    AgentStatus,
    CodeQualityReport,
    ErrorCode,
    PerformanceReport,
    SecurityReport,
)

APP_NAME = "pr_reviewer"
USER_ID = "local_user"

# Result name -> (output_key the agent writes to session state, its schema).
REPORTS: dict[str, tuple[str, type[BaseModel]]] = {
    "security": ("security_report", SecurityReport),
    "performance": ("performance_report", PerformanceReport),
    "code_quality": ("code_quality_report", CodeQualityReport),
}


async def review_diff(diff: str) -> dict[str, AgentResult]:
    """Send one diff to all three reviewers at once.

    Always returns all three entries. A failed reviewer gets status=error and
    does not affect the other two.
    """
    runner = InMemoryRunner(agent=parallel_reviewers, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID
    )

    # The diff is the only message; every parallel branch receives it unchanged.
    async for _event in runner.run_async(
        user_id=USER_ID,
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=diff)]),
    ):
        pass

    completed = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    if completed is None:
        raise RuntimeError("ADK review session disappeared before report collection")

    return {
        name: _collect(completed.state, output_key, schema)
        for name, (output_key, schema) in REPORTS.items()
    }


def _collect(state: dict[str, Any], output_key: str, schema: type[BaseModel]) -> AgentResult:
    result_type = AgentResult[schema]

    def failed(code: ErrorCode, message: str) -> AgentResult:
        return result_type(status=AgentStatus.ERROR, error=AgentError(code=code, message=message))

    if recorded := state.get(error_key(output_key)):
        return failed(ErrorCode(recorded["code"]), recorded["message"])
    if output_key not in state:
        return failed(ErrorCode.NO_OUTPUT, "The reviewer finished without returning a report.")
    try:
        report = schema.model_validate(state[output_key])
    except ValidationError as exc:
        return failed(ErrorCode.INVALID_OUTPUT, f"Report did not match the schema ({exc.error_count()} errors).")
    return result_type(status=AgentStatus.OK, report=report)
