"""Builds compact, portable LLM handoff cartridges from scrubbed chats."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from .parser import parse_chat
from .scrubber import ScrubStats, extract_and_dedupe_code, extract_decisions_and_dead_ends


def _est_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, round(len(text) / 4))


@dataclass
class BatonResult:
    cartridge_markdown: str
    original_chars: int
    cartridge_chars: int
    original_tokens_est: int
    cartridge_tokens_est: int
    savings_pct: float
    stats: ScrubStats
    collapsed_summary: List[str] = field(default_factory=list)
    decisions: List[str] = field(default_factory=list)
    dead_ends: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "tool": "baton",
            "llm_tokens_used": 0,
            "original_chars": self.original_chars,
            "cartridge_chars": self.cartridge_chars,
            "original_tokens_est": self.original_tokens_est,
            "cartridge_tokens_est": self.cartridge_tokens_est,
            "tokens_saved_est": max(0, self.original_tokens_est - self.cartridge_tokens_est),
            "savings_pct": round(self.savings_pct, 1),
            "stats": {
                "original_turns": self.stats.original_turns,
                "filler_lines_stripped": self.stats.filler_lines_stripped,
                "code_blocks_total": self.stats.code_blocks_total,
                "code_blocks_collapsed": self.stats.code_blocks_collapsed,
                "duplicate_errors_collapsed": self.stats.duplicate_errors_collapsed,
            },
            "collapsed_summary": self.collapsed_summary,
            "decisions": self.decisions,
            "dead_ends": self.dead_ends,
            "cartridge_markdown": self.cartridge_markdown,
        }


def build_cartridge(raw_chat: str) -> BatonResult:
    """Compile any bloated LLM chat transcript into a compact handoff cartridge."""
    turns = parse_chat(raw_chat)
    blocks, prose_by_turn, stats = extract_and_dedupe_code(turns)
    decisions, dead_ends = extract_decisions_and_dead_ends(turns, prose_by_turn)

    # Goal = first substantive user turn (trimmed cleanly)
    goal = ""
    for t in turns:
        if t.role == "user":
            candidate = prose_by_turn.get(t.index, "").strip()
            if candidate:
                goal = candidate.splitlines()[0][:240]
                break

    # Next task = last user turn (trimmed cleanly)
    next_task = ""
    for t in reversed(turns):
        if t.role == "user":
            candidate = prose_by_turn.get(t.index, "").strip()
            if candidate:
                next_task = candidate[:360]
                break

    # Separate final vs superseded code blocks
    final_blocks = [b for b in blocks if b.superseded_by is None]
    collapsed_summary: List[str] = []
    for b in final_blocks:
        if b.version_num > 1:
            label = b.file_hint or (", ".join(sorted(b.symbols)[:2]) or b.lang or "snippet")
            collapsed_summary.append(
                f"Collapsed {b.version_num - 1} earlier draft(s) of `{label}` -> kept final version (T{b.turn_index})"
            )

    lines: List[str] = [
        "# BATON HANDOFF CARTRIDGE",
        "Continue seamlessly from this compressed state (do NOT repeat dead ends or rewrite unchanged code).",
        "",
        "## GOAL",
        goal or "(See final code and next task below.)",
        "",
    ]

    if decisions:
        lines.append("## DECISIONS & CONSTRAINTS")
        for d in decisions:
            lines.append(f"- {d}")
        lines.append("")

    if dead_ends:
        lines.append("## DEAD ENDS (DO NOT REPEAT)")
        for de in dead_ends:
            lines.append(f"- {de}")
        lines.append("")

    if final_blocks:
        lines.append("## FINAL CODE STATE")
        for b in final_blocks:
            label = b.file_hint or (", ".join(sorted(b.symbols)[:2]) or f"block-{b.block_id}")
            ver_tag = f" (final v{b.version_num}, T{b.turn_index})" if b.version_num > 1 else f" (T{b.turn_index})"
            lines.append(f"### `{label}`{ver_tag}")
            lines.append(f"```{b.lang}")
            lines.append(b.code)
            lines.append("```")
            lines.append("")

    if next_task:
        lines.append("## NEXT TASK")
        lines.append(next_task)

    md = "\n".join(lines).strip() + "\n"
    orig_tok = _est_tokens(raw_chat)
    cart_tok = _est_tokens(md)
    pct = max(0.0, (1.0 - (cart_tok / orig_tok)) * 100.0) if orig_tok else 0.0

    return BatonResult(
        cartridge_markdown=md,
        original_chars=len(raw_chat),
        cartridge_chars=len(md),
        original_tokens_est=orig_tok,
        cartridge_tokens_est=cart_tok,
        savings_pct=pct,
        stats=stats,
        collapsed_summary=collapsed_summary,
        decisions=decisions,
        dead_ends=dead_ends,
    )
