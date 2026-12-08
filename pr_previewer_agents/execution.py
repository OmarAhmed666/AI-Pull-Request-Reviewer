"""Parallel ADK execution and collection, isolated from specialist definitions.

ParallelAgent is deprecated in ADK. If it is removed, only this module and
agent.py need to change; the specialist agents and schemas stay as they are.
"""

from typing import Any

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import BaseModel, ValidationError

from .agent import error_key, guarded, parallel_reviewers
from .code_quality_agent import code_quality_agent
from .diff_format import number_diff_lines
from .performance_agent import performance_agent
from .schemas import (
    AgentError,
    AgentResult,
    AgentStatus,
    CodeQualityReport,
    ErrorCode,
    PerformanceReport,
    SecurityReport,
)
from .security_agent import security_agent

APP_NAME = "pr_reviewer"
USER_ID = "local_user"

# Result name -> (reviewer agent, the report schema it writes to its output_key).
REPORTS: dict[str, tuple[LlmAgent, type[BaseModel]]] = {
    "security": (security_agent, SecurityReport),
    "performance": (performance_agent, PerformanceReport),
    "code_quality": (code_quality_agent, CodeQualityReport),
}


async def review_diff(diff: str) -> dict[str, AgentResult]:
    """Send one diff to all three reviewers at once (3 LLM calls).

    Always returns all three entries. A failed reviewer gets status=error and
    does not affect the other two.
    """
    state = await _run(parallel_reviewers, number_diff_lines(diff))
    return {
        name: _collect(state, agent.output_key, schema)
        for name, (agent, schema) in REPORTS.items()
    }


async def review_diff_with_one_agent(name: str, diff: str) -> AgentResult:
    """Run a single reviewer alone (1 LLM call), for evals.

    Same input formatting, prompt, schema and error handling as review_diff.
    """
    agent, schema = REPORTS[name]
    state = await _run(guarded(agent.clone()), number_diff_lines(diff))
    return _collect(state, agent.output_key, schema)


async def _run(root: BaseAgent, text: str) -> dict[str, Any]:
    """Run an agent tree on one user message and return the final session state."""
    runner = InMemoryRunner(agent=root, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID
    )

    # The diff is the only message; every parallel branch receives it unchanged.
    async for _event in runner.run_async(
        user_id=USER_ID,
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=text)]),
    ):
        pass

    completed = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    if completed is None:
        raise RuntimeError("ADK review session disappeared before report collection")
    return completed.state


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
