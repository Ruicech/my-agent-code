# Worktree Agent

Worktree Agent is a local coding-agent harness built around a parent-agent and child-agent workflow.

It lets a parent agent plan work, create tasks, allocate isolated git worktrees, delegate implementation to child agents, review diffs, and record closeout metadata. The project is designed for experimenting with modern coding-agent architecture: tools, permissions, skills, context compression, recovery, worktree isolation, and observability.

## Documentation

- [English Documentation](README.en.md)
- [中文文档](README.zh-CN.md)

## Highlights

- Parent agent orchestration
- Worktree-isolated child agents
- Task and worktree lifecycle tracking
- Permission gate for sensitive operations
- Skill discovery and on-demand skill loading
- Context compression and error recovery
- Closeout records for completed work
- Streamlit dashboard for tasks, worktrees, events, status, and diff review

## Quick Start

Install dependencies:

```powershell
uv sync
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env`, then run the agent:

```powershell
uv run python agents\worktree_agent.py
```

Run the dashboard:

```powershell
uv run streamlit run dashboard\app.py
```

Open:

```text
http://localhost:8501
```

## Safety

Do not commit `.env`, `.tasks/`, `.worktrees/`, local logs, or virtual environments. Commit `.env.example` instead of your real `.env`.
