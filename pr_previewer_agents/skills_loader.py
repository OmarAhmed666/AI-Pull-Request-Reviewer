"""Load each reviewer's review knowledge from an Agent Skill folder.

Each skill is a standard SKILL.md folder (agentskills.io format), parsed with
ADK's own loader. It is preloaded into the agent's instruction when the
module is imported, instead of being offered through ADK's SkillToolset: the
toolset makes the model call a load_skill tool first, which is an extra LLM
call per agent and would break the 3-calls-per-review rule.
"""

from pathlib import Path

from google.adk.skills import load_skill_from_dir

SKILLS_DIR = Path(__file__).with_name("skills")


def skill_instructions(name: str) -> str:
    """SKILL.md body followed by every file in references/, as prompt text."""
    skill = load_skill_from_dir(SKILLS_DIR / name)
    parts = [skill.instructions.strip()]
    for ref_name in sorted(skill.resources.list_references()):
        content = skill.resources.get_reference(ref_name)
        if not isinstance(content, str):
            raise ValueError(f"skill {name}: reference {ref_name} is not text")
        parts.append(content.strip())
    text = "\n\n".join(parts)
    # ADK fills {name} placeholders in instructions from session state, so a
    # stray brace in skill text would fail or leak state at run time.
    if "{" in text or "}" in text:
        raise ValueError(f"skill {name}: curly braces are not allowed in skill text")
    return text
