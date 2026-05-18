# Worktree Agent

Worktree Agent 是一个本地 coding-agent harness，核心模式是“父 agent 编排 + 子 agent 执行 + git worktree 隔离”。

父 agent 负责理解需求、创建任务、分配独立 worktree、调用子 agent、验收结果、记录收尾信息。子 agent 在自己的 worktree 中独立思考和执行，最后只把总结返回给父 agent。

这个项目主要用于学习和实验现代 coding agent 架构，包括工具系统、权限系统、技能系统、上下文压缩、错误恢复、worktree 隔离和可观测 Dashboard。

## 主要能力

- **父 agent 编排**：主 agent 负责规划、分派、验收和收尾。
- **worktree 隔离**：有风险或可并行的改动放到独立 git worktree 中。
- **子 agent**：子 agent 拥有独立上下文，并在指定 worktree 中工作。
- **工具系统**：支持 shell、文件、任务、worktree、diff、事件、技能和 closeout 工具。
- **权限系统**：敏感操作可以要求用户确认。
- **技能系统**：自动发现 `skills/*/SKILL.md`，需要时按需加载。
- **上下文压缩**：历史过长时压缩旧消息，工具输出过长时截断。
- **错误恢复**：模型临时失败自动重试，上下文过长时压缩后重试。
- **收尾记录**：记录任务总结、改动文件、检查结果、验收决策和原因。
- **Dashboard**：用 Streamlit 查看任务、worktree、事件、状态和 diff。

## 项目结构

```text
agents/
  worktree_agent.py        CLI 入口，父/子 agent loop
  worktree_tools.py        工具 schema 和 handler 组装
  worktree_manager.py      worktree 生命周期、status、diff、closeout
  task_manager.py          任务 JSON 状态
  event_bus.py             JSONL 生命周期事件
  file_state.py            原子状态文件写入
  skill_registry.py        技能发现和加载
  worktree_permissions.py  权限判断
  worktree_prompts.py      系统提示词模板
  worktree_context.py      上下文压缩
  worktree_recovery.py     模型调用重试和恢复

dashboard/
  app.py                   Streamlit Dashboard

skills/
  */SKILL.md               可选技能
```

运行时会生成：

```text
.tasks/
.worktrees/
```

这些是本地运行状态，不应该提交到 Git。

## 环境要求

- Python 3.11+
- Git
- `uv`
- Anthropic API key，或兼容 Anthropic API 格式的服务

依赖由 `uv` 管理：

```text
pyproject.toml
uv.lock
```

## 安装

安装依赖：

```powershell
uv sync
```

创建本地环境变量文件：

```powershell
Copy-Item .env.example .env
```

然后编辑 `.env`，填入自己的 API key：

```env
ANTHROPIC_API_KEY=your_api_key
MODEL_ID=deepseek-chat
ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic
```

如果使用 Anthropic 官方服务，可以不设置 `ANTHROPIC_BASE_URL`，并使用 Anthropic 的模型 ID。

## 启动 Agent

```powershell
uv run python agents\worktree_agent.py
```

启动后会看到：

```text
worktree-agent >>
```

退出：

```text
q
exit
```

## 启动 Dashboard

```powershell
uv run streamlit run dashboard\app.py
```

浏览器打开：

```text
http://localhost:8501
```

Dashboard 可以查看：

- 任务列表和任务详情
- worktree 列表
- worktree 的 `git status`
- worktree 的 diff stat 和完整 diff
- closeout 收尾记录
- 生命周期事件
- 状态文件位置

关闭 Dashboard：

```text
Ctrl+C
```

如果服务在后台运行，可以通过端口关闭：

```powershell
Get-NetTCPConnection -LocalPort 8501 | ForEach-Object {
  Stop-Process -Id $_.OwningProcess
}
```

## 核心工作流

```text
用户提出需求
  -> 父 agent 创建或更新 task
  -> 父 agent 创建 worktree
  -> 父 agent 调用 worktree_agent_run
  -> 子 agent 在 worktree 中工作
  -> 父 agent 查看 worktree_status 和 worktree_diff
  -> 父 agent 记录 worktree_closeout
  -> 父 agent keep 或 remove worktree
```

当前实现不会自动把子 agent 的改动合并回主工作区。建议先通过 `worktree_diff` 验收，再手动合并，或后续再实现安全的 merge/apply 流程。

## 工具列表

### 基础工具

- `bash`：在当前工作目录执行 shell 命令。
- `read_file`：读取文件。
- `write_file`：写入文件。
- `edit_file`：替换文件中的精确文本。

### 任务工具

- `task_create`
- `task_list`
- `task_get`
- `task_update`
- `task_bind_worktree`

### Worktree 工具

- `worktree_create`：创建 git worktree。
- `worktree_list`：列出已记录的 worktree。
- `worktree_status`：查看某个 worktree 的 git status。
- `worktree_diff`：查看 status、diff stat 和可选完整 diff。
- `worktree_run`：在某个 worktree 中运行命令。
- `worktree_agent_run`：在某个 worktree 中启动子 agent。
- `worktree_closeout`：记录总结、改动文件、检查结果、决策和原因。
- `worktree_keep`：标记 worktree 为保留。
- `worktree_remove`：删除 worktree。
- `worktree_events`：查看最近的生命周期事件。

### 技能工具

- `skill_list`：列出可用技能。
- `skill_load`：在需要时加载某个技能的完整内容。

## 技能系统

技能文件放在：

```text
skills/<skill-name>/SKILL.md
```

推荐格式：

```markdown
---
name: code-review
description: Perform thorough code reviews.
---

# Code Review Skill

技能说明写在这里。
```

启动时，agent 会扫描 `skills/`，并把简短技能清单放入父 agent 和子 agent 的 system prompt。

完整技能内容不会默认塞入上下文。只有模型调用下面工具时才会加载：

```text
skill_load(name)
```

这样既能保留专业能力，又不会让默认上下文膨胀。

## 提示词覆盖

默认提示词在：

```text
agents/worktree_prompts.py
```

也可以用文件覆盖：

```text
agents/prompts/parent.md
agents/prompts/child_code.md
agents/prompts/child_explore.md
```

可用占位符：

```text
parent.md: {workdir}, {skills}
child_*.md: {worktree_path}, {skills}
```

## 权限模式

权限系统由环境变量控制：

```text
AGENT_PERMISSION_MODE
```

支持：

```text
ask       默认模式，敏感操作需要确认
auto      自动允许 ask 级别操作
readonly  拒绝 ask 级别操作
```

示例：

```powershell
$env:AGENT_PERMISSION_MODE="ask"
```

典型规则：

- 只读工具默认允许。
- task/worktree 元数据更新默认允许。
- 文件写入和可能修改状态的 shell 命令通常需要确认。
- 明显危险操作直接拒绝。

直接拒绝的例子：

```text
sudo
shutdown
reboot
rm -rf /
git reset --hard
git clean -fd
写 .env
写 .git/*
```

## 上下文压缩和错误恢复

上下文压缩配置：

```text
AGENT_CONTEXT_MAX_CHARS=60000
AGENT_CONTEXT_KEEP_RECENT=12
AGENT_CONTEXT_SUMMARY_CHARS=10000
AGENT_TOOL_RESULT_MAX_CHARS=12000
```

错误恢复配置：

```text
AGENT_RECOVERY_MAX_RETRIES=3
AGENT_RECOVERY_BASE_DELAY=1.0
AGENT_RECOVERY_MAX_DELAY=12.0
```

错误恢复会处理：

- rate limit
- timeout
- 临时服务错误
- overloaded API 响应
- 上下文长度错误

如果模型提示上下文过长，agent 会强制压缩上下文并重试。

## 状态文件

任务状态：

```text
.tasks/task_*.json
```

worktree 索引：

```text
.worktrees/index.json
```

事件日志：

```text
.worktrees/events.jsonl
```

task 和 worktree index 使用 `agents/file_state.py` 中的原子写入，降低 JSON 写坏的风险。

## Git 注意事项

不要提交密钥和本地运行状态。

建议忽略：

```gitignore
.env
.venv/
.idea/
__pycache__/
dashboard/*.log
.tasks/
.worktrees/
```

应该提交 `.env.example`，不要提交 `.env`。

## 当前限制

- 还没有自动 `worktree_merge` 或 `worktree_apply`。
- shell 工具仍使用 `shell=True`，权限系统能降低风险，但不能完全消除风险。
- 还没有测试套件。
- Dashboard 目前以只读观测为主。
- 子 agent 是同步执行，不是后台 worker 进程。

## 建议下一步

1. 为 manager、权限、上下文压缩、错误恢复补 pytest。
2. 在 `worktree_diff` 后增加安全 merge/apply 工作流。
3. 在 Dashboard 里加入权限确认和 closeout 编辑。
4. 把常用 shell 操作拆成结构化工具，减少任意 shell 使用。
