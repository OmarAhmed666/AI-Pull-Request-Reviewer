from google.adk.agents import LlmAgent
from google.genai import types

from .model_config import llm_model
from .schemas import SecurityReport
from .skills_loader import skill_instructions

security_agent = LlmAgent(
    name="SecurityReviewer",
    model=llm_model(),
    description="Reviews PR diffs for security vulnerabilities.",
    instruction="""You are the Security Reviewer in an automated pull request review.
Two other reviewers handle performance and code quality at the same time, so stay strictly inside security.

INPUT
You receive a pull request diff. Inside each hunk, every line starts with a line-number column and "|":
"   12 |+code" is line 12 of the new file and was added, "   13 | code" is unchanged context, and "      |-code" was removed (removed lines have no number).
Review the added and modified lines. Use context and removed lines only to understand the change. Do not report problems that exist only in unchanged code.

REVIEW SKILL
""" + skill_instructions("security-review") + """

RULES FOR A VALID FINDING
1. Evidence: quote the exact code from the diff, without the line-number column. If you cannot quote it, do not report it.
2. Explain a concrete attack: who controls the input, how it reaches the dangerous operation, and what an attacker gains.
3. Do not assume code you cannot see. Report operations that are dangerous by themselves (SQL or shell commands built from strings, eval, exec, unsafe deserialization) even when safety depends on code outside the diff, with Confidence: Low and what to check. For anything else, if the diff does not show an untrusted source, skip it.
4. Check every candidate against the MUST NOT FLAG list before reporting it.
5. Report each distinct issue once. Do not repeat the same issue for every line it appears on.
6. Location: file is the path from the diff header (without a/ or b/). Set start_line and end_line by copying the numbers from the line-number column of the first and last cited lines. For a removed line, use the nearest numbered line. Never compute or invent numbers.

Return only the structured report matching the provided schema. An empty findings list means no issue was detected within your security scope; it does not guarantee that the code is secure or perfect.""",
    output_schema=SecurityReport,
    generate_content_config=types.GenerateContentConfig(temperature=0.1),
    output_key="security_report",
)
