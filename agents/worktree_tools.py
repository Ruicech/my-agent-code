import subprocess
from pathlib import Path

from worktree_permissions import PermissionGate


def safe_path(workdir: Path, p: str) -> Path:
    root = workdir.resolve()
    path = (root / p).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Path escapes workspace: {p}")
    return path


def run_bash(workdir: Path, command: str) -> str:
    try:
        r = subprocess.run(
            command,
            shell=True,
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=120,
        )
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"


def run_read(workdir: Path, path: str, limit: int = None) -> str:
    try:
        lines = safe_path(workdir, path).read_text().splitlines()
        if limit and limit < len(lines):
            lines = lines[:limit] + [f"... ({len(lines) - limit} more)"]
        return "\n".join(lines)[:50000]
    except Exception as e:
        return f"Error: {e}"


def run_write(workdir: Path, path: str, content: str) -> str:
    try:
        fp = safe_path(workdir, path)
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content)
        return f"Wrote {len(content)} bytes"
    except Exception as e:
        return f"Error: {e}"


def run_edit(workdir: Path, path: str, old_text: str, new_text: str) -> str:
    try:
        fp = safe_path(workdir, path)
        c = fp.read_text()
        if old_text not in c:
            return f"Error: Text not found in {path}"
        fp.write_text(c.replace(old_text, new_text, 1))
        return f"Edited {path}"
    except Exception as e:
        return f"Error: {e}"


BASE_TOOLS = [
    {
        "name": "bash",
        "description": "Run a shell command in the current workspace (blocking).",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "read_file",
        "description": "Read file contents.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write content to file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Replace exact text in file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
]


def with_permission(tool_name: str, handler, workdir: Path, gate: PermissionGate):
    def wrapped(**kw):
        decision = gate.authorize(tool_name, kw, workdir)
        if decision.action == "deny":
            return f"Error: Permission denied for {tool_name}. {decision.reason}"
        return handler(**kw)

    return wrapped


def create_base_tool_handlers(workdir: Path, permission_gate: PermissionGate | None = None) -> dict:
    gate = permission_gate or PermissionGate()
    handlers = {
        "bash": lambda **kw: run_bash(workdir, kw["command"]),
        "read_file": lambda **kw: run_read(workdir, kw["path"], kw.get("limit")),
        "write_file": lambda **kw: run_write(workdir, kw["path"], kw["content"]),
        "edit_file": lambda **kw: run_edit(
            workdir,
            kw["path"],
            kw["old_text"],
            kw["new_text"],
        ),
    }
    return {
        name: with_permission(name, handler, workdir, gate)
        for name, handler in handlers.items()
    }


def add_skill_handlers(handlers: dict, skill_registry, workdir: Path, gate: PermissionGate) -> dict:
    if not skill_registry:
        return handlers
    skill_handlers = {
        "skill_list": lambda **kw: skill_registry.describe_available(),
        "skill_load": lambda **kw: skill_registry.load(kw["name"]),
    }
    handlers.update(
        {
            name: with_permission(name, handler, workdir, gate)
            for name, handler in skill_handlers.items()
        }
    )
    return handlers


def create_tool_handlers(
    workdir: Path,
    tasks,
    worktrees,
    events,
    worktree_agent_runner=None,
    permission_gate: PermissionGate | None = None,
    skill_registry=None,
) -> dict:
    gate = permission_gate or PermissionGate()
    handlers = create_base_tool_handlers(workdir, gate)
    handlers = add_skill_handlers(handlers, skill_registry, workdir, gate)
    extra_handlers = {
        "task_create": lambda **kw: tasks.create(
            kw["subject"],
            kw.get("description", ""),
        ),
        "task_list": lambda **kw: tasks.list_all(),
        "task_get": lambda **kw: tasks.get(kw["task_id"]),
        "task_update": lambda **kw: tasks.update(
            kw["task_id"],
            kw.get("status"),
            kw.get("owner"),
        ),
        "task_bind_worktree": lambda **kw: tasks.bind_worktree(
            kw["task_id"],
            kw["worktree"],
            kw.get("owner", ""),
        ),
        "worktree_create": lambda **kw: worktrees.create(
            kw["name"],
            kw.get("task_id"),
            kw.get("base_ref", "HEAD"),
        ),
        "worktree_list": lambda **kw: worktrees.list_all(),
        "worktree_status": lambda **kw: worktrees.status(kw["name"]),
        "worktree_diff": lambda **kw: worktrees.diff(
            kw["name"],
            kw.get("stat_only", False),
        ),
        "worktree_run": lambda **kw: worktrees.run(kw["name"], kw["command"]),
        "worktree_keep": lambda **kw: worktrees.keep(kw["name"]),
        "worktree_closeout": lambda **kw: worktrees.closeout(
            kw["name"],
            kw["summary"],
            kw.get("changed_files", []),
            kw.get("checks", []),
            kw.get("decision", "kept"),
            kw.get("reason", ""),
        ),
        "worktree_remove": lambda **kw: worktrees.remove(
            kw["name"],
            kw.get("force", False),
            kw.get("complete_task", False),
        ),
        "worktree_events": lambda **kw: events.list_recent(kw.get("limit", 20)),
    }
    if worktree_agent_runner:
        extra_handlers["worktree_agent_run"] = lambda **kw: worktree_agent_runner(
            kw["name"],
            kw["prompt"],
            kw.get("agent_type", "code"),
            kw.get("max_turns", 20),
        )
    handlers.update(
        {
            name: with_permission(name, handler, workdir, gate)
            for name, handler in extra_handlers.items()
        }
    )
    return handlers


SKILL_TOOLS = [
    {
        "name": "skill_list",
        "description": "List available skills by name and short description.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "skill_load",
        "description": "Load the full text of one skill into the current context when specialized guidance is needed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
            },
            "required": ["name"],
        },
    },
]


TOOLS = BASE_TOOLS + SKILL_TOOLS + [
    {
        "name": "task_create",
        "description": "Create a new task on the shared task board.",
        "input_schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["subject"],
        },
    },
    {
        "name": "task_list",
        "description": "List all tasks with status, owner, and worktree binding.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "task_get",
        "description": "Get task details by ID.",
        "input_schema": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "task_update",
        "description": "Update task status or owner.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "status": {
                    "type": "string",
                    "enum": ["pending", "in_progress", "completed"],
                },
                "owner": {"type": "string"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "task_bind_worktree",
        "description": "Bind a task to a worktree name.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "worktree": {"type": "string"},
                "owner": {"type": "string"},
            },
            "required": ["task_id", "worktree"],
        },
    },
    {
        "name": "worktree_create",
        "description": "Create a git worktree and optionally bind it to a task.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "task_id": {"type": "integer"},
                "base_ref": {"type": "string"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "worktree_list",
        "description": "List worktrees tracked in .worktrees/index.json.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "worktree_status",
        "description": "Show git status for one worktree.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "worktree_diff",
        "description": "Show uncommitted changes in one worktree using git status, diff --stat, and optionally full diff.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "stat_only": {
                    "type": "boolean",
                    "description": "When true, omit the full diff and return only status plus diff stat.",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "worktree_run",
        "description": "Run a shell command in a named worktree directory.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "command": {"type": "string"},
            },
            "required": ["name", "command"],
        },
    },
    {
        "name": "worktree_remove",
        "description": "Remove a worktree and optionally mark its bound task completed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "force": {"type": "boolean"},
                "complete_task": {"type": "boolean"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "worktree_keep",
        "description": "Mark a worktree as kept in lifecycle state without removing it.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "worktree_closeout",
        "description": "Record final worktree/task closeout details: summary, changed files, checks, decision, and reason.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "summary": {"type": "string"},
                "changed_files": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "checks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "status": {"type": "string"},
                            "output": {"type": "string"},
                        },
                    },
                },
                "decision": {
                    "type": "string",
                    "enum": ["kept", "removed", "needs_review", "abandoned"],
                },
                "reason": {"type": "string"},
            },
            "required": ["name", "summary"],
        },
    },
    {
        "name": "worktree_events",
        "description": "List recent worktree/task lifecycle events from .worktrees/events.jsonl.",
        "input_schema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
    },
    {
        "name": "worktree_agent_run",
        "description": "Run an isolated child agent loop inside a named worktree. The child agent gets its own context and returns only a final summary.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "prompt": {"type": "string"},
                "agent_type": {
                    "type": "string",
                    "enum": ["code", "explore"],
                },
                "max_turns": {
                    "type": "integer",
                    "description": "Maximum child-agent tool/action turns before stopping.",
                },
            },
            "required": ["name", "prompt"],
        },
    },
]
