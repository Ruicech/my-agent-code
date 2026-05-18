import json
import subprocess
from pathlib import Path

import pandas as pd
import streamlit as st


st.set_page_config(
    page_title="Worktree Agent Dashboard",
    page_icon="",
    layout="wide",
)


def detect_repo_root(cwd: Path) -> Path:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return Path(result.stdout.strip())
    except Exception:
        pass
    return cwd


REPO_ROOT = detect_repo_root(Path.cwd())
TASKS_DIR = REPO_ROOT / ".tasks"
WORKTREES_DIR = REPO_ROOT / ".worktrees"
WORKTREE_INDEX = WORKTREES_DIR / "index.json"
EVENTS_LOG = WORKTREES_DIR / "events.jsonl"


def load_json(path: Path, fallback):
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"error": str(exc), "path": str(path)}


def load_tasks() -> list[dict]:
    if not TASKS_DIR.exists():
        return []
    tasks = []
    for path in sorted(TASKS_DIR.glob("task_*.json")):
        data = load_json(path, {})
        if isinstance(data, dict):
            data["_path"] = str(path)
            tasks.append(data)
    return tasks


def load_worktrees() -> list[dict]:
    data = load_json(WORKTREE_INDEX, {"worktrees": []})
    if isinstance(data, dict):
        return data.get("worktrees", [])
    return []


def load_events(limit: int = 200) -> list[dict]:
    if not EVENTS_LOG.exists():
        return []
    lines = EVENTS_LOG.read_text(encoding="utf-8").splitlines()[-limit:]
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except Exception:
            events.append({"event": "parse_error", "raw": line})
    return events


def run_git(path: Path, args: list[str], timeout: int = 30) -> str:
    if not path.exists():
        return f"Missing path: {path}"
    result = subprocess.run(
        ["git", *args],
        cwd=path,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    output = (result.stdout + result.stderr).strip()
    return output or "(no output)"


def as_table(items: list[dict], columns: list[str] | None = None) -> pd.DataFrame:
    if not items:
        return pd.DataFrame(columns=columns or [])
    frame = pd.DataFrame(items)
    if columns:
        for column in columns:
            if column not in frame:
                frame[column] = ""
        return frame[columns]
    return frame


def status_counts(items: list[dict], key: str) -> dict:
    counts = {}
    for item in items:
        value = item.get(key) or "(empty)"
        counts[value] = counts.get(value, 0) + 1
    return counts


def show_metric_row(tasks: list[dict], worktrees: list[dict], events: list[dict]) -> None:
    task_counts = status_counts(tasks, "status")
    worktree_counts = status_counts(worktrees, "status")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Tasks", len(tasks))
    col2.metric("In Progress", task_counts.get("in_progress", 0))
    col3.metric("Worktrees", len(worktrees))
    col4.metric("Events", len(events))
    if worktree_counts:
        st.caption("Worktree states: " + ", ".join(f"{k}={v}" for k, v in worktree_counts.items()))


def show_tasks(tasks: list[dict]) -> None:
    st.subheader("Tasks")
    columns = ["id", "status", "subject", "owner", "worktree", "last_worktree", "worktree_state"]
    st.dataframe(as_table(tasks, columns), use_container_width=True, hide_index=True)

    task_options = [f"#{task.get('id')} {task.get('subject', '')}" for task in tasks]
    if not task_options:
        st.info("No task files found in .tasks.")
        return

    selected = st.selectbox("Task detail", task_options)
    task = tasks[task_options.index(selected)]
    left, right = st.columns([1, 1])
    with left:
        st.json(task)
    with right:
        closeout = task.get("closeout")
        if closeout:
            st.markdown("**Closeout**")
            st.write(closeout.get("summary", ""))
            st.dataframe(as_table(closeout.get("checks", [])), use_container_width=True, hide_index=True)
            if closeout.get("changed_files"):
                st.code("\n".join(closeout["changed_files"]), language="text")
        else:
            st.info("No closeout recorded for this task.")


def show_worktrees(worktrees: list[dict]) -> None:
    st.subheader("Worktrees")
    columns = ["name", "status", "branch", "task_id", "path", "created_at", "closed_at"]
    st.dataframe(as_table(worktrees, columns), use_container_width=True, hide_index=True)

    names = [item.get("name") for item in worktrees if item.get("name")]
    if not names:
        st.info("No worktrees found in .worktrees/index.json.")
        return

    selected_name = st.selectbox("Worktree detail", names)
    worktree = next(item for item in worktrees if item.get("name") == selected_name)
    path = Path(worktree.get("path", ""))

    left, right = st.columns([1, 1])
    with left:
        st.json(worktree)
    with right:
        st.markdown("**Git Status**")
        st.code(run_git(path, ["status", "--short", "--branch"]), language="text")

    st.markdown("**Diff**")
    stat_only = st.toggle("Stat only", value=True)
    diff_stat = run_git(path, ["diff", "--stat"], timeout=60)
    st.code(diff_stat, language="diff")
    if not stat_only:
        diff = run_git(path, ["diff"], timeout=120)
        st.code(diff[:50000], language="diff")


def show_events(events: list[dict]) -> None:
    st.subheader("Events")
    if not events:
        st.info("No events found in .worktrees/events.jsonl.")
        return
    flattened = []
    for event in reversed(events):
        flattened.append(
            {
                "event": event.get("event"),
                "ts": event.get("ts"),
                "task_id": (event.get("task") or {}).get("id"),
                "worktree": (event.get("worktree") or {}).get("name"),
                "error": event.get("error", ""),
            }
        )
    st.dataframe(as_table(flattened), use_container_width=True, hide_index=True)
    selected = st.selectbox("Event detail", list(range(len(events))), format_func=lambda i: events[::-1][i].get("event", "event"))
    st.json(events[::-1][selected])


def show_files() -> None:
    st.subheader("State Files")
    state_files = [
        TASKS_DIR,
        WORKTREE_INDEX,
        EVENTS_LOG,
    ]
    for path in state_files:
        exists = "yes" if path.exists() else "no"
        st.write(f"`{path}` exists={exists}")


def main() -> None:
    st.title("Worktree Agent Dashboard")
    st.caption(f"Repo root: {REPO_ROOT}")

    with st.sidebar:
        st.header("Controls")
        if st.button("Refresh"):
            st.rerun()
        event_limit = st.slider("Event limit", 20, 1000, 200, step=20)
        st.markdown("Run agent:")
        st.code("uv run python agents\\worktree_agent.py", language="powershell")

    tasks = load_tasks()
    worktrees = load_worktrees()
    events = load_events(event_limit)

    show_metric_row(tasks, worktrees, events)

    tab_overview, tab_tasks, tab_worktrees, tab_events, tab_files = st.tabs(
        ["Overview", "Tasks", "Worktrees", "Events", "State Files"]
    )

    with tab_overview:
        col1, col2 = st.columns(2)
        with col1:
            show_tasks(tasks)
        with col2:
            show_worktrees(worktrees)

    with tab_tasks:
        show_tasks(tasks)

    with tab_worktrees:
        show_worktrees(worktrees)

    with tab_events:
        show_events(events)

    with tab_files:
        show_files()


if __name__ == "__main__":
    main()
