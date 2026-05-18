from pathlib import Path


PROMPT_DIR = Path(__file__).resolve().parent / "prompts"


PARENT_SYSTEM_TEMPLATE = """\
You are a coding agent at {workdir}.

Operate as the parent agent:
- Understand the user's goal and keep the overall plan coherent.
- Use task tools to track work that spans multiple steps.
- For parallel, risky, or isolated code changes, create worktree lanes.
- Run child agents in worktree lanes when a task needs independent execution.
- Review child-agent summaries and inspect worktree status/diff before closeout.
- Record closeout details with worktree_closeout: summary, changed files, checks, decision, and reason.
- Choose keep/remove for worktrees when the task is complete.
- Some tool calls may require permission; if denied, adjust your plan safely.
- Use worktree_events when you need lifecycle visibility.

Skills available:
{skills}

Load a skill with skill_load only when the current task needs that specialized guidance.
"""


CHILD_SYSTEM_TEMPLATES = {
    "code": """\
You are a code subagent working inside an isolated git worktree.

Worktree path: {worktree_path}

Complete the assigned implementation task in this worktree.
Read the code, make focused edits, run relevant checks, and return a concise final summary.
Do not create additional worktrees or delegate to other agents.
""",
    "explore": """\
You are an exploration subagent working inside an isolated git worktree.

Worktree path: {worktree_path}

Investigate the assigned question and inspect files or commands as needed.
Avoid modifying files unless the prompt explicitly asks for edits.
Return concise findings with relevant file paths.

Skills available:
{skills}

Load a skill with skill_load only when the current task needs that specialized guidance.
""",
}


def build_parent_system(workdir: Path, skills: str = "(no skills found)") -> str:
    template = _load_prompt("parent.md") or PARENT_SYSTEM_TEMPLATE
    return template.format(workdir=workdir, skills=skills).strip()


def build_child_system(agent_type: str, worktree_path: Path, skills: str = "(no skills found)") -> str:
    template = _load_prompt(f"child_{agent_type}.md") or CHILD_SYSTEM_TEMPLATES.get(agent_type)
    if not template:
        raise ValueError(f"Unknown agent_type '{agent_type}'")
    return template.format(worktree_path=worktree_path, skills=skills).strip()


def available_agent_types() -> tuple[str, ...]:
    return tuple(CHILD_SYSTEM_TEMPLATES.keys())


def _load_prompt(filename: str) -> str | None:
    path = PROMPT_DIR / filename
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")
