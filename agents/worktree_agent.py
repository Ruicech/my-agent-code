import os
import subprocess
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv
from event_bus import EventBus
from skill_registry import SkillRegistry
from task_manager import TaskManager
from worktree_context import ContextCompressor
from worktree_permissions import PermissionGate
from worktree_prompts import available_agent_types, build_child_system, build_parent_system
from worktree_recovery import RecoveryPolicy
from worktree_tools import BASE_TOOLS, SKILL_TOOLS, TOOLS, create_base_tool_handlers, create_tool_handlers, add_skill_handlers
from worktree_manager import WorktreeManager

load_dotenv(override=True)
if os.getenv("ANTHROPIC_BASE_URL"):
    os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)

client = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL"))
MODEL = os.environ["MODEL_ID"]

WORKDIR = Path.cwd()

def detect_repo_root(cwd: Path) -> Path | None:
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            return None
        root = Path(r.stdout.strip())
        return root if root.exists() else None
    except Exception:
        return None

REPO_ROOT = detect_repo_root(WORKDIR) or WORKDIR

SKILLS = SkillRegistry(REPO_ROOT / "skills")
SKILL_SUMMARY = SKILLS.describe_available()

SYSTEM = build_parent_system(WORKDIR, SKILL_SUMMARY)
CONTEXT = ContextCompressor()
RECOVERY = RecoveryPolicy()

EVENTS = EventBus(REPO_ROOT / ".worktrees" / "events.jsonl")
TASKS = TaskManager(REPO_ROOT / ".tasks")


WORKTREES = WorktreeManager(REPO_ROOT, TASKS, EVENTS)


def extract_text(content) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "\n".join(parts).strip()


def run_agent_loop(
    messages: list,
    system: str,
    tools: list,
    tool_handlers: dict,
    *,
    label: str = "agent",
    max_turns: int | None = None,
) -> str:
    turns = 0
    while True:
        if max_turns is not None and turns >= max_turns:
            return f"Stopped after reaching max_turns={max_turns}."
        turns += 1
        compact_result = CONTEXT.compact(messages)
        if compact_result.changed:
            print(
                f"> {label}.context_compact: "
                f"{compact_result.compacted_messages} messages, "
                f"{compact_result.before_chars}->{compact_result.after_chars} chars"
            )

        recovery_result = RECOVERY.call_model(
            lambda: client.messages.create(
                model=MODEL,
                system=system,
                messages=messages,
                tools=tools,
                max_tokens=8000,
            ),
            messages,
            CONTEXT,
            label=label,
        )
        if recovery_result.response is None:
            return f"Error: model call failed after {recovery_result.attempts} attempts: {recovery_result.error}"
        response = recovery_result.response
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            return extract_text(response.content)

        results = []
        for block in response.content:
            if block.type == "tool_use":
                handler = tool_handlers.get(block.name)
                try:
                    output = handler(**block.input) if handler else f"Unknown tool: {block.name}"
                except Exception as e:
                    output = f"Error: {e}"
                    print(f"> {label}.tool_error.{block.name}: {e}")
                output = CONTEXT.trim_tool_result(str(output))
                print(f"> {label}.{block.name}:")
                print(str(output)[:200])
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(output),
                    }
                )
        messages.append({"role": "user", "content": results})


def run_worktree_agent(
    name: str,
    prompt: str,
    agent_type: str = "code",
    max_turns: int = 20,
) -> str:
    if agent_type not in available_agent_types():
        return f"Error: Unknown agent_type '{agent_type}'"

    worktree_path = WORKTREES.path_for(name)
    EVENTS.emit(
        "worktree_agent.start",
        worktree={"name": name, "path": str(worktree_path), "agent_type": agent_type},
    )
    child_messages = [{"role": "user", "content": prompt}]
    child_gate = PermissionGate()
    child_handlers = create_base_tool_handlers(worktree_path, child_gate)
    child_handlers = add_skill_handlers(child_handlers, SKILLS, worktree_path, child_gate)
    child_system = build_child_system(agent_type, worktree_path, SKILL_SUMMARY)

    try:
        summary = run_agent_loop(
            child_messages,
            child_system,
            BASE_TOOLS + SKILL_TOOLS,
            child_handlers,
            label=f"child:{name}",
            max_turns=max(1, min(int(max_turns or 20), 50)),
        )
        EVENTS.emit(
            "worktree_agent.done",
            worktree={"name": name, "path": str(worktree_path), "agent_type": agent_type},
        )
        return summary or "(child agent returned no text)"
    except Exception as e:
        EVENTS.emit(
            "worktree_agent.failed",
            worktree={"name": name, "path": str(worktree_path), "agent_type": agent_type},
            error=str(e),
        )
        raise


TOOL_HANDLERS = create_tool_handlers(
    WORKDIR,
    TASKS,
    WORKTREES,
    EVENTS,
    worktree_agent_runner=run_worktree_agent,
    skill_registry=SKILLS,
)


def agent_loop(messages: list):
    return run_agent_loop(messages, SYSTEM, TOOLS, TOOL_HANDLERS, label="parent")

if __name__ == "__main__":
    print(f"Repo root: {REPO_ROOT}")
    if not WORKTREES.git_available:
        print("Note: Not in a git repo. worktree_* tools will return errors.")

    history = []
    while True:
        try:
            query = input("\033[36mworktree-agent >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            break
        if query.strip().lower() in ("q", "exit", ""):
            break
        history.append({"role": "user", "content": query})
        final_text = agent_loop(history)
        if final_text:
            print(final_text)
        else:
            response_content = history[-1]["content"]
            if isinstance(response_content, list):
                for block in response_content:
                    if hasattr(block, "text"):
                        print(block.text)
        print()
