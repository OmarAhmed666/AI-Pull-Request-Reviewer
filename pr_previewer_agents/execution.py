"""Parallel ADK execution and collection, isolated from specialist definitions.

ParallelAgent is deprecated in ADK. If it is removed, only this module and
agent.py need to change; the specialist agents and schemas stay as they are.
"""

import asyncio
from typing import Any

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.plugins.base_plugin import BasePlugin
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
from .scope_check import split_out_of_scope
from .security_agent import security_agent
from .static_analysis import ALL_TOOLS, static_hints, unavailable_hints

APP_NAME = "pr_reviewer"
USER_ID = "local_user"

# Result name -> (reviewer agent, the report schema it writes to its output_key).
REPORTS: dict[str, tuple[LlmAgent, type[BaseModel]]] = {
    "security": (security_agent, SecurityReport),
    "performance": (performance_agent, PerformanceReport),
    "code_quality": (code_quality_agent, CodeQualityReport),
}


async def review_diff(
    diff: str, plugins: list[BasePlugin] | None = None, sources: dict[str, str] | None = None
) -> dict[str, AgentResult]:
    """Send one diff to all three reviewers at once (3 LLM calls).

    Always returns all three entries. A failed reviewer gets status=error and
    does not affect the other two. plugins are ADK observers (the system eval
    records time and tokens with one); a normal review passes none. sources (path -> full new file) is used
    only by Ruff and the code checks; the reviewers still receive just the diff.
    """
    state = await _run(parallel_reviewers, diff, plugins=plugins, sources=sources)
    return {
        name: _collect(name, diff, state, sources)
        for name, (agent, schema) in REPORTS.items()
    }


async def review_diff_with_one_agent(
    name: str, diff: str, hint_tools: tuple[str, ...] = ALL_TOOLS
) -> AgentResult:
    """Run a single reviewer alone (1 LLM call), for evals.

    Same input formatting, prompt, schema and error handling as review_diff.
    hint_tools lets evals measure the reviewers without hints.
    """
    agent, _ = REPORTS[name]
    state = await _run(guarded(agent.clone()), diff, hint_tools)
    return _collect(name, diff, state)


async def _run(
    root: BaseAgent,
    diff: str,
    hint_tools: tuple[str, ...] = ALL_TOOLS,
    plugins: list[BasePlugin] | None = None,
    sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run an agent tree on one diff and return the final session state."""
    runner = InMemoryRunner(agent=root, app_name=APP_NAME, plugins=plugins)
    # Ruff hints (no LLM call) go into session state; ADK fills them into
    # the {..._static_analysis} placeholders of the performance and code quality
    # instructions. The security instruction has no placeholder.
    try:
        hints = await asyncio.to_thread(static_hints, diff, hint_tools, sources)
    except Exception:  # hints are optional; a tool failure must never fail the review
        hints = unavailable_hints()
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, state=hints
    )

    # The numbered diff is the only message; every parallel branch receives it unchanged.
    text = number_diff_lines(diff)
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


def _collect(
    name: str, diff: str, state: dict[str, Any], sources: dict[str, str] | None = None
) -> AgentResult:
    agent, schema = REPORTS[name]
    output_key = agent.output_key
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
    kept, removed = split_out_of_scope(name, report.findings, diff, sources)
    return result_type(
        status=AgentStatus.OK,
        report=report.model_copy(update={"findings": kept}),
        suppressed=[{"reason": reason, "finding": f.model_dump(mode="json")} for f, reason in removed],
    )
