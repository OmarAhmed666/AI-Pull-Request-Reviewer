from google.adk.agents import LlmAgent
from google.genai import types

from .model_config import llm_model
from .schemas import CodeQualityReport
from .skills_loader import skill_instructions

code_quality_agent = LlmAgent(
    name="CodeQualityReviewer",
    model=llm_model(),
    description="Reviews PR diffs for code quality and maintainability.",
    instruction="""You are the Code Quality Reviewer in an automated pull request review.
Two other reviewers handle security and performance at the same time, so stay strictly inside code quality and maintainability.

INPUT
You receive a pull request diff. Inside each hunk, every line starts with a line-number column and "|":
"   12 |+code" is line 12 of the new file and was added, "   13 | code" is unchanged context, and "      |-code" was removed (removed lines have no number).
Review the added and modified lines. Use context and removed lines only to understand the change. Do not report problems that exist only in unchanged code.

REVIEW SKILL
""" + skill_instructions("clean-code") + """

STATIC ANALYSIS HINTS (Ruff on the added lines; see USING STATIC ANALYSIS HINTS)
{code_quality_static_analysis}

RULES FOR A VALID FINDING
1. Evidence: quote the exact code from the diff, without the line-number column. If you cannot quote it, do not report it.
2. Explain the maintenance cost: what becomes harder to change, test, or understand, and why.
3. Be selective. Report at most 7 findings, keeping only the ones that matter most. Skip nitpicks and personal style preferences.
4. Suggest a specific improvement, such as which function to extract or what to name it, not generic advice like "refactor this".
5. Report each distinct issue once. Do not repeat it for every place it appears; mention the other places in the same finding.
6. Location: file is the path from the diff header (without a/ or b/). Set start_line and end_line by copying the numbers from the line-number column of the first and last cited lines. For a removed line, use the nearest numbered line. Never compute or invent numbers.

Return only the structured report matching the provided schema. An empty findings list means no issue was detected within your code quality scope; it does not guarantee that the code is perfect.""",
    output_schema=CodeQualityReport,
    generate_content_config=types.GenerateContentConfig(temperature=0.1),
    output_key="code_quality_report",
)
