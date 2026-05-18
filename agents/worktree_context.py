import json
import os
from dataclasses import dataclass


@dataclass
class CompactResult:
    changed: bool
    before_chars: int
    after_chars: int
    compacted_messages: int


class ContextCompressor:
    def __init__(
        self,
        max_chars: int | None = None,
        keep_recent: int | None = None,
        max_summary_chars: int | None = None,
        max_tool_result_chars: int | None = None,
    ):
        self.max_chars = max_chars or int(os.getenv("AGENT_CONTEXT_MAX_CHARS", "60000"))
        self.keep_recent = keep_recent or int(os.getenv("AGENT_CONTEXT_KEEP_RECENT", "12"))
        self.max_summary_chars = max_summary_chars or int(os.getenv("AGENT_CONTEXT_SUMMARY_CHARS", "10000"))
        self.max_tool_result_chars = max_tool_result_chars or int(os.getenv("AGENT_TOOL_RESULT_MAX_CHARS", "12000"))

    def compact(self, messages: list, force: bool = False) -> CompactResult:
        before = estimate_messages_chars(messages)
        if not force and before <= self.max_chars:
            return CompactResult(False, before, before, 0)

        split_at = max(0, len(messages) - self.keep_recent)
        split_at = self._adjust_split(messages, split_at)
        if split_at <= 0:
            return CompactResult(False, before, before, 0)

        compacted = messages[:split_at]
        kept = messages[split_at:]
        summary = self._summarize(compacted)
        messages[:] = [{"role": "user", "content": summary}] + kept

        after = estimate_messages_chars(messages)
        return CompactResult(True, before, after, len(compacted))

    def force_compact(self, messages: list) -> CompactResult:
        return self.compact(messages, force=True)

    def trim_tool_result(self, content: str) -> str:
        if len(content) <= self.max_tool_result_chars:
            return content
        omitted = len(content) - self.max_tool_result_chars
        return (
            content[: self.max_tool_result_chars]
            + f"\n\n[tool result truncated: {omitted} chars omitted]"
        )

    def _adjust_split(self, messages: list, split_at: int) -> int:
        if split_at >= len(messages):
            return split_at
        while split_at > 0 and is_tool_result_message(messages[split_at]):
            split_at -= 1
        return split_at

    def _summarize(self, messages: list) -> str:
        lines = [
            "[Context compacted]",
            f"Compacted {len(messages)} older messages. Recent messages are preserved verbatim.",
            "",
            "Older context summary:",
        ]
        for i, message in enumerate(messages, start=1):
            role = message.get("role", "unknown")
            text = message_to_preview(message, limit=900)
            if text:
                lines.append(f"{i}. {role}: {text}")

        summary = "\n".join(lines)
        if len(summary) <= self.max_summary_chars:
            return summary
        omitted = len(summary) - self.max_summary_chars
        return summary[: self.max_summary_chars] + f"\n\n[summary truncated: {omitted} chars omitted]"


def estimate_messages_chars(messages: list) -> int:
    return sum(len(message_to_preview(message, limit=None)) for message in messages)


def is_tool_result_message(message: dict) -> bool:
    content = message.get("content")
    if not isinstance(content, list):
        return False
    return any(isinstance(block, dict) and block.get("type") == "tool_result" for block in content)


def message_to_preview(message: dict, limit: int | None = 1000) -> str:
    content = message.get("content", "")
    text = content_to_text(content)
    text = " ".join(text.split())
    if limit is not None and len(text) > limit:
        return text[:limit] + f"... [{len(text) - limit} chars omitted]"
    return text


def content_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content)

    parts = []
    for block in content:
        if isinstance(block, dict):
            kind = block.get("type")
            if kind == "text":
                parts.append(block.get("text", ""))
            elif kind == "tool_result":
                parts.append(f"[tool_result] {block.get('content', '')}")
            elif kind == "tool_use":
                parts.append(f"[tool_use:{block.get('name', 'unknown')}] {json.dumps(block.get('input', {}))}")
            else:
                parts.append(json.dumps(block, ensure_ascii=False))
            continue

        kind = getattr(block, "type", None)
        if kind == "text":
            parts.append(getattr(block, "text", ""))
        elif kind == "tool_use":
            name = getattr(block, "name", "unknown")
            tool_input = getattr(block, "input", {})
            parts.append(f"[tool_use:{name}] {json.dumps(tool_input, ensure_ascii=False)}")
        else:
            text = getattr(block, "text", None)
            parts.append(text if text is not None else str(block))
    return "\n".join(parts)
