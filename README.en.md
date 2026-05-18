# Worktree Agent

Worktree Agent is a local coding-agent harness built around a parent-agent and child-agent workflow.

The parent agent plans, creates tasks, allocates isolated git worktrees, delegates focused work to child agents, reviews their output, records closeout metadata, and leaves the final merge/apply decision to the user.

It is intended as a learning and experimentation project for modern coding-agent architecture: tools, permissions, skills, context compression, recovery, worktree isolation, and observability.

## Highlights

- **Parent agent orchestration**: one main agent plans, delegates, reviews, and closes out work.
- **Worktree isolation**: risky or parallel changes happen in separate git worktrees.
- **Child agents**: a child agent gets its own context and works inside one worktree.
- **Tool system**: shell, file, task, worktree, diff, event, skill, and closeout tools.
- **Permission gate**: sensitive operations can require user approval.
- **Skill system**: discovers `skills/*/SKILL.md` and loads skills on demand.
- **Context compression**: trims old history and oversized tool output.
- **Error recovery**: retries temporary model failures and recovers from context-length errors.
- **Closeout records**: stores summaries, changed files, checks, decisions, and reasons.
- **Dashboard**: Streamlit UI for tasks, worktrees, events, status, and diff review.

## Project Structure

```text
agents/
  worktree_agent.py        CLI entrypoint and parent/child agent loop
  worktree_tools.py        Tool schemas and handler wiring
  worktree_manager.py      Worktree lifecycle, status, diff, closeout
  task_manager.py          Task JSON state
  event_bus.py             JSONL lifecycle events
  file_state.py            Atomic state-file writes
  skill_registry.py        Skill discovery and loading
  worktree_permissions.py  Permission decisions
  worktree_prompts.py      System prompt templates
  worktree_context.py      Context compression
  worktree_recovery.py     Model-call retry and recovery

dashboard/
  app.py                   Streamlit dashboard

skills/
  */SKILL.md               Optional agent skills
```

Runtime state is written to:

```text
.tasks/
.worktrees/
```

These directories are local runtime state and should not be committed.

## Requirements

- Python 3.11+
- Git
- `uv`
- An Anthropic API key or an Anthropic-compatible endpoint

Dependencies are managed with `uv` through:

```text
pyproject.toml
uv.lock
```

## Setup

Install dependencies:

```powershell
uv sync
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and set your API key:

```env
ANTHROPIC_API_KEY=your_api_key
MODEL_ID=deepseek-chat
ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
```

For native Anthropic usage, leave `ANTHROPIC_BASE_URL` unset and use an Anthropic model ID.

## Run the Agent

```powershell
uv run python agents\worktree_agent.py
```

The CLI prompt looks like:

```text
worktree-agent >>
```

Exit with:

```text
q
exit
```

## Run the Dashboard

```powershell
uv run streamlit run dashboard\app.py
```

Open:

```text
http://localhost:8501
```

The dashboard shows:

- task list and task detail
- worktree list
- worktree `git status`
- worktree diff stat and full diff
- closeout records
- lifecycle events
- state-file locations

Stop the dashboard with `Ctrl+C` in the terminal that started it.

If it is running in the background, stop the process using port `8501`:

```powershell
Get-NetTCPConnection -LocalPort 8501 | ForEach-Object {
  Stop-Process -Id $_.OwningProcess
}
```

## Core Workflow

```text
User request
  -> parent agent creates or updates task
  -> parent agent creates a worktree
  -> parent agent calls worktree_agent_run
  -> child agent works inside that worktree
  -> parent agent reviews worktree_status and worktree_diff
  -> parent agent records worktree_closeout
  -> parent agent keeps or removes the worktree
```

The current implementation intentionally does **not** auto-merge child-agent changes back into the main worktree. Review with `worktree_diff` first, then merge/apply manually or add that workflow later.

## Tools

### Base Tools

- `bash`: run a shell command in the current workspace.
- `read_file`: read a file.
- `write_file`: write a file.
- `edit_file`: replace exact text in a file.

### Task Tools

- `task_create`
- `task_list`
- `task_get`
- `task_update`
- `task_bind_worktree`

### Worktree Tools

- `worktree_create`: create a git worktree.
- `worktree_list`: list tracked worktrees.
- `worktree_status`: show git status for one worktree.
- `worktree_diff`: show status, diff stat, and optionally full diff.
- `worktree_run`: run a command inside a worktree.
- `worktree_agent_run`: run a child agent inside a worktree.
- `worktree_closeout`: record summary, changed files, checks, decision, and reason.
- `worktree_keep`: mark a worktree as kept.
- `worktree_remove`: remove a worktree.
- `worktree_events`: show recent lifecycle events.

### Skill Tools

- `skill_list`: list available skills.
- `skill_load`: load the full text of one skill when needed.

## Skill System

Skills live under:

```text
skills/<skill-name>/SKILL.md
```

Recommended format:

```markdown
---
name: code-review
description: Perform thorough code reviews.
---

# Code Review Skill

Skill instructions go here.
```

At startup, the agent scans `skills/` and adds a compact skill manifest to the parent and child system prompts.

Full skill content is loaded only when the model calls:

```text
skill_load(name)
```

This keeps the default context small while still making specialized guidance available.

## Prompt Overrides

Default prompt templates are in:

```text
agents/worktree_prompts.py
```

You can override them with:

```text
agents/prompts/parent.md
agents/prompts/child_code.md
agents/prompts/child_explore.md
```

Available placeholders:

```text
parent.md: {workdir}, {skills}
child_*.md: {worktree_path}, {skills}
```

## Permission Modes

The permission system is controlled by:

```text
AGENT_PERMISSION_MODE
```

Supported modes:

```text
ask       default; sensitive actions ask for confirmation
auto      automatically allow ask-level actions
readonly  deny ask-level actions
```

Example:

```powershell
$env:AGENT_PERMISSION_MODE="ask"
```

Common operations:

- read-only tools are allowed
- task/worktree metadata updates are allowed
- file writes and shell commands that may mutate state usually ask
- destructive patterns are denied

Denied examples include:

```text
sudo
shutdown
reboot
rm -rf /
git reset --hard
git clean -fd
writing .env
writing .git/*
```

## Context and Recovery

Context compression settings:

```text
AGENT_CONTEXT_MAX_CHARS=60000
AGENT_CONTEXT_KEEP_RECENT=12
AGENT_CONTEXT_SUMMARY_CHARS=10000
AGENT_TOOL_RESULT_MAX_CHARS=12000
```

Recovery settings:

```text
AGENT_RECOVERY_MAX_RETRIES=3
AGENT_RECOVERY_BASE_DELAY=1.0
AGENT_RECOVERY_MAX_DELAY=12.0
```

The recovery policy handles:

- rate limits
- timeouts
- transient service errors
- overloaded API responses
- context-length failures

If the model reports a context-length error, the agent forces a context compaction and retries.

## State Files

Task state:

```text
.tasks/task_*.json
```

Worktree index:

```text
.worktrees/index.json
```

Events:

```text
.worktrees/events.jsonl
```

Task and worktree index writes use atomic replacement through `agents/file_state.py`.

## Git Hygiene

Do not commit secrets or runtime state.

Recommended ignored files:

```gitignore
.env
.venv/
.idea/
__pycache__/
dashboard/*.log
.tasks/
.worktrees/
```

Commit `.env.example`, not `.env`.

## Current Limitations

- No automatic `worktree_merge` or `worktree_apply` yet.
- Shell commands still use `shell=True`; permission checks reduce risk but do not remove it.
- There is no test suite yet.
- Dashboard is read-only and observability-focused.
- Child agents are synchronous, not background worker processes.

## Suggested Next Steps

1. Add pytest coverage for managers, permissions, context compression, and recovery.
2. Add a safe merge/apply workflow after `worktree_diff`.
3. Add dashboard actions for approval and closeout editing.
4. Add structured command tools to reduce arbitrary shell usage.
