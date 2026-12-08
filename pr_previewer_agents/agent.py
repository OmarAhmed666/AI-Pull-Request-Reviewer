"""The ParallelAgent that runs the three reviewers side by side.

ADK's ParallelAgent cancels every branch as soon as one branch raises. Each
reviewer is therefore wrapped in a BranchGuard that turns its failure into an
error entry in session state, so the other two reviewers still finish.

ParallelAgent is deprecated in ADK. A migration replaces only this module and
execution.py; the specialist agents and report schemas stay unchanged.
"""

import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent, ParallelAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.adk.utils.context_utils import Aclosing
from google.genai import errors
from pydantic import ValidationError

from .code_quality_agent import code_quality_agent
from .performance_agent import performance_agent
from .schemas import ErrorCode
from .security_agent import security_agent

logger = logging.getLogger(__name__)


def error_key(output_key: str) -> str:
    """State key where a reviewer's failure is recorded, next to its report key."""
    return f"{output_key}__error"


def describe_error(exc: Exception) -> dict[str, str]:
    """Map an exception to the {code, message} stored in state for that reviewer."""
    if isinstance(exc, errors.APIError) and exc.code == 429:
        code = ErrorCode.QUOTA_EXHAUSTED
        message = "The free Gemini quota or rate limit was reached. It was not retried; try again later."
    elif isinstance(exc, errors.APIError):
        code = ErrorCode.MODEL_ERROR
        message = f"Gemini API error {exc.code}: {exc.message}"
    elif isinstance(exc, ValidationError):
        code = ErrorCode.INVALID_OUTPUT
        message = f"The model response did not match the report schema ({exc.error_count()} errors)."
    else:
        code = ErrorCode.INTERNAL_ERROR
        message = f"{type(exc).__name__}: {exc}"
    return {"code": code.value, "message": message[:500]}


class BranchGuard(BaseAgent):
    """Runs one reviewer and records any failure instead of raising it."""

    @property
    def reviewer(self) -> LlmAgent:
        return self.sub_agents[0]

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        try:
            async with Aclosing(self.reviewer.run_async(ctx)) as events:
                async for event in events:
                    yield event
        except Exception as exc:  # CancelledError is a BaseException and still propagates.
            logger.warning("%s failed", self.reviewer.name, exc_info=True)
            yield Event(
                invocation_id=ctx.invocation_id,
                author=self.name,
                branch=ctx.branch,
                actions=EventActions(
                    state_delta={error_key(self.reviewer.output_key): describe_error(exc)}
                ),
            )


def _guarded(reviewer: LlmAgent) -> BranchGuard:
    return BranchGuard(
        name=f"{reviewer.name}Branch",
        description=f"Failure isolation for {reviewer.name}.",
        sub_agents=[reviewer],
    )


REVIEWERS = (security_agent, performance_agent, code_quality_agent)

parallel_reviewers = ParallelAgent(
    name="ParallelPRReviewers",
    sub_agents=[_guarded(reviewer) for reviewer in REVIEWERS],
)

# ADK looks for this name (`adk web`, `adk run`).
root_agent = parallel_reviewers
