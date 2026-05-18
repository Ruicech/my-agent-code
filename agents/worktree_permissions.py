import os
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PermissionDecision:
    action: str
    reason: str


class PermissionGate:
    def __init__(self, mode: str | None = None):
        self.mode = (mode or os.getenv("AGENT_PERMISSION_MODE") or "ask").lower()

    def authorize(self, tool_name: str, args: dict, workdir: Path) -> PermissionDecision:
        decision = self._decide(tool_name, args, workdir)
        if decision.action != "ask":
            return decision
        if self.mode in ("allow", "auto", "trusted"):
            return PermissionDecision("allow", f"Auto-approved: {decision.reason}")
        if self.mode in ("deny", "readonly", "read-only"):
            return PermissionDecision("deny", f"Denied by permission mode: {decision.reason}")
        return self._ask_user(tool_name, args, workdir, decision.reason)

    def _decide(self, tool_name: str, args: dict, workdir: Path) -> PermissionDecision:
        if tool_name in (
            "read_file",
            "task_list",
            "task_get",
            "skill_list",
            "skill_load",
            "worktree_list",
            "worktree_status",
            "worktree_diff",
            "worktree_events",
        ):
            return PermissionDecision("allow", "Read-only tool")

        if tool_name == "bash":
            return self._decide_command(args.get("command", ""))

        if tool_name == "worktree_run":
            return self._decide_command(args.get("command", ""))

        if tool_name in ("write_file", "edit_file"):
            path = str(args.get("path", ""))
            if self._path_looks_sensitive(path):
                return PermissionDecision("deny", f"Sensitive path: {path}")
            return PermissionDecision("ask", f"{tool_name} may modify {path}")

        if tool_name in (
            "worktree_create",
            "task_create",
            "task_update",
            "task_bind_worktree",
            "worktree_keep",
            "worktree_closeout",
        ):
            return PermissionDecision("allow", "Agent workspace metadata change")

        if tool_name == "worktree_agent_run":
            return PermissionDecision("ask", "Starts an autonomous child agent loop")

        if tool_name == "worktree_remove":
            if args.get("force"):
                return PermissionDecision("ask", "Force-removes a worktree")
            return PermissionDecision("ask", "Removes a worktree")

        return PermissionDecision("ask", f"Unknown tool risk: {tool_name}")

    def _decide_command(self, command: str) -> PermissionDecision:
        normalized = " ".join(command.lower().split())
        deny_patterns = [
            "rm -rf /",
            "sudo",
            "shutdown",
            "reboot",
            "> /dev/",
            "format ",
            "diskpart",
            "git reset --hard",
            "git clean -fd",
            "remove-item -recurse",
            "remove-item -force",
            "del /s",
            "rmdir /s",
        ]
        if any(pattern in normalized for pattern in deny_patterns):
            return PermissionDecision("deny", f"Dangerous command pattern: {command}")

        first = self._first_command_word(command)
        readonly_commands = {
            "ls",
            "dir",
            "pwd",
            "echo",
            "type",
            "cat",
            "rg",
            "find",
            "git",
            "python",
            "python3",
            "pytest",
            "npm",
        }
        readonly_git = (
            normalized.startswith("git status")
            or normalized.startswith("git diff")
            or normalized.startswith("git log")
            or normalized.startswith("git show")
            or normalized.startswith("git branch")
        )
        readonly_npm = (
            normalized.startswith("npm test")
            or normalized.startswith("npm run")
            or normalized.startswith("npm exec")
        )
        readonly_python = (
            normalized.startswith("python -m py_compile")
            or normalized.startswith("python -m pytest")
            or normalized.startswith("python -c")
        )
        if readonly_git or readonly_npm or readonly_python:
            return PermissionDecision("allow", "Recognized read/check command")

        if first in readonly_commands and not self._looks_mutating(normalized):
            return PermissionDecision("allow", "Low-risk command")

        return PermissionDecision("ask", f"Shell command may modify state: {command}")

    def _first_command_word(self, command: str) -> str:
        try:
            parts = shlex.split(command, posix=False)
        except ValueError:
            parts = command.split()
        return parts[0].lower() if parts else ""

    def _looks_mutating(self, normalized: str) -> bool:
        mutating_terms = [
            ">",
            ">>",
            "set-content",
            "add-content",
            "new-item",
            "copy-item",
            "move-item",
            "remove-item",
            "mkdir",
            "touch",
            "git add",
            "git commit",
            "git merge",
            "git rebase",
            "git checkout",
            "git switch",
            "git worktree",
            "npm install",
            "pip install",
        ]
        return any(term in normalized for term in mutating_terms)

    def _path_looks_sensitive(self, path: str) -> bool:
        lowered = path.replace("\\", "/").lower()
        return lowered in (".env", ".env.local") or lowered.startswith(".git/")

    def _ask_user(self, tool_name: str, args: dict, workdir: Path, reason: str) -> PermissionDecision:
        print(f"\nPermission required for {tool_name} in {workdir}")
        print(f"Reason: {reason}")
        print(f"Args: {args}")
        try:
            answer = input("Allow? [y/N] ").strip().lower()
        except EOFError:
            return PermissionDecision("deny", "No interactive approval available")
        if answer in ("y", "yes"):
            return PermissionDecision("allow", "Approved by user")
        return PermissionDecision("deny", "Rejected by user")
