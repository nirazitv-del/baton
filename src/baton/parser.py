"""Multi-format AI chat parser for Baton (Markdown, transcripts, ChatGPT/Claude JSON)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import List

_HEADING_TURN_RE = re.compile(
    r"^(?:#{1,6}\s*|\*\*)(You|User|Human|Me|Assistant|ChatGPT|Claude|Gemini|DeepSeek|Copilot|AI|Model|System)(?:\*\*)?:?\s*(.*)$",
    re.IGNORECASE,
)
_INLINE_TURN_RE = re.compile(
    r"^(You|User|Human|Me|Assistant|ChatGPT|Claude|Gemini|DeepSeek|Copilot|AI|Model|System):\s*(.*)$",
    re.IGNORECASE,
)

_USER_ROLES = frozenset({"you", "user", "human", "me"})
_ASSISTANT_ROLES = frozenset({"assistant", "chatgpt", "claude", "gemini", "deepseek", "copilot", "ai", "model"})


@dataclass
class ChatTurn:
    index: int
    role: str  # "user" | "assistant" | "system"
    content: str


def _norm_role(label: str) -> str:
    low = label.strip().lower()
    if low in _USER_ROLES:
        return "user"
    if low in _ASSISTANT_ROLES:
        return "assistant"
    return "system"


def _parse_json_export(raw: str) -> List[ChatTurn]:
    """Parse common JSON chat exports: message lists, ChatGPT mapping, or Claude chat_messages."""
    data = json.loads(raw)
    turns: List[ChatTurn] = []

    if isinstance(data, list):
        # Standard OpenAI/generic `[{"role": "user", "content": "..."}]`
        for item in data:
            if not isinstance(item, dict):
                continue
            role = item.get("role") or item.get("sender") or item.get("author") or "user"
            if isinstance(role, dict):
                role = role.get("role", "user")
            content = item.get("content") or item.get("text") or ""
            if isinstance(content, list):
                content = "\n".join(str(p.get("text", p) if isinstance(p, dict) else p) for p in content)
            if isinstance(content, str) and content.strip():
                turns.append(ChatTurn(index=len(turns) + 1, role=_norm_role(str(role)), content=content.strip()))
        return turns

    if isinstance(data, dict):
        # Claude export format: {"chat_messages": [{"sender": "human", "text": "..."}]}
        if isinstance(data.get("chat_messages"), list):
            for msg in data["chat_messages"]:
                if not isinstance(msg, dict):
                    continue
                role = _norm_role(str(msg.get("sender", "user")))
                text = msg.get("text") or ""
                if not text and isinstance(msg.get("content"), list):
                    text = "\n".join(str(c.get("text", "")) for c in msg["content"] if isinstance(c, dict))
                if text.strip():
                    turns.append(ChatTurn(index=len(turns) + 1, role=role, content=text.strip()))
            return turns

        # Standard {"messages": [...]}
        if isinstance(data.get("messages"), list):
            return _parse_json_export(json.dumps(data["messages"]))

        # ChatGPT export mapping: {"mapping": {node_id: {"message": {...}}}}
        if isinstance(data.get("mapping"), dict):
            items = []
            for node in data["mapping"].values():
                if not isinstance(node, dict):
                    continue
                msg = node.get("message")
                if not isinstance(msg, dict):
                    continue
                author = msg.get("author", {})
                role = author.get("role", "") if isinstance(author, dict) else ""
                if role not in ("user", "assistant", "system"):
                    continue
                content = msg.get("content", {})
                parts = content.get("parts", []) if isinstance(content, dict) else []
                text = "\n".join(str(p) for p in parts if isinstance(p, str)).strip()
                if text:
                    ts = msg.get("create_time") or 0
                    items.append((ts, role, text))
            items.sort(key=lambda x: x[0])
            for _, role, text in items:
                turns.append(ChatTurn(index=len(turns) + 1, role=_norm_role(role), content=text))
            return turns

    return turns


def parse_chat(text: str) -> List[ChatTurn]:
    """Parse raw text, Markdown transcripts, or JSON exports into ChatTurns."""
    cleaned = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []

    if cleaned.startswith(("{", "[")):
        try:
            json_turns = _parse_json_export(cleaned)
            if json_turns:
                return json_turns
        except json.JSONDecodeError:
            pass

    turns: List[ChatTurn] = []
    cur_role = "user"
    buf: List[str] = []
    in_fence = False

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            turns.append(ChatTurn(index=len(turns) + 1, role=cur_role, content=body))

    for line in cleaned.splitlines():
        st = line.strip()
        if st.startswith(("```", "~~~")):
            in_fence = not in_fence
            buf.append(line)
            continue

        if not in_fence:
            mh = _HEADING_TURN_RE.match(st)
            if mh:
                flush()
                buf = []
                cur_role = _norm_role(mh.group(1))
                rest = mh.group(2).strip()
                if rest:
                    buf.append(rest)
                continue
            mi = _INLINE_TURN_RE.match(st)
            if mi:
                # Guard against URLs/JSON labels — role must match known chat labels
                flush()
                buf = []
                cur_role = _norm_role(mi.group(1))
                rest = mi.group(2).strip()
                if rest:
                    buf.append(rest)
                continue

        buf.append(line)

    flush()
    return turns
