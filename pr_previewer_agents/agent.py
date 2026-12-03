from google.adk.agents import ParallelAgent
from .security_agent import security_agent
from .performance_agent import performance_agent
from .code_quality_agent import code_quality_agent
from google.adk.models import Gemini


parallel_reviewers = ParallelAgent(
    name="ParallelPRReviewers",
    sub_agents=[security_agent, performance_agent, code_quality_agent],
)

# ADK looks for this name. For now the parallel group is the entry point.
root_agent = parallel_reviewers
