"""Deterministic 0-token scrubbing: filler stripping, code supersession, error dedup."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Dict, List, Optional, Set, Tuple

from .parser import ChatTurn

_FENCE_RE = re.compile(r"```([A-Za-z0-9_+.-]*)[ \t]*\n(.*?)```", re.DOTALL)
_FILE_HINT_RE = re.compile(
    r"(?:^|\n)[ \t]*(?://|#|/\*|--|<!--)[ \t]*(?:file:\s*)?([A-Za-z0-9_./\\-]+\.[A-Za-z0-9]{1,8})",
    re.IGNORECASE,
)
_PRE_HEADER_FILE_RE = re.compile(r"`([A-Za-z0-9_./\\-]+\.[A-Za-z0-9]{1,8})`")
_SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|interface|type|const|fn|func|struct)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)

# Common polite assistant filler & boilerplate sentences (stripped deterministically)
_FILLER_LINE_RE = re.compile(
    r"^(?:"
    r"sure[,!.]?|certainly[,!.]?|of course[,!.]?|absolutely[,!.]?|great question[,!.]?|good catch[,!.]?|"
    r"happy to help[,!.]?|glad to help[,!.]?|no problem[,!.]?|thanks for sharing[,!.]?|"
    r"i(?:'m| am) sorry[^.\n]*[.!]|i apologize[^.\n]*[.!]|my apologies[^.\n]*[.!]|"
    r"let me know if (?:you )?(?:need|have|want)[^.\n]*[.!?]?|"
    r"hope this helps[^.\n]*[.!?]?|feel free to ask[^.\n]*[.!?]?|"
    r"you(?:'re| are) right[,!.]?[^.\n]*[.!]|"
    r"here(?:'s| is) the (?:updated|revised|fixed|complete|full|corrected)[^:\n]*:?|"
    r"below is the (?:updated|revised|fixed|complete|full|corrected)[^:\n]*:?|"
    r"good luck[^.\n]*[.!?]?"
    r")[ \t]*$",
    re.IGNORECASE,
)

_DEAD_END_USER_RE = re.compile(
    r"\b(?:didn'?t work|doesn'?t work|still (?:fail|broken|getting|error|crash)|same error|failed|not working|broke|wrong output|throws? an? error|syntaxerror|typeerror|importerror|keyerror|attributeerror|exception|traceback)\b",
    re.IGNORECASE,
)

_DECISION_RE = re.compile(
    r"\b(?:let'?s use|we(?:'ll| will) use|decided to|must (?:use|keep|avoid|stay)|do not|don'?t use|never use|requirement:|constraint:|keep it|zero[- ]dependenc|no external|switch(?:ed)? to|prefer)\b",
    re.IGNORECASE,
)

_ERROR_BLOCK_RE = re.compile(
    r"(?:Traceback \(most recent call last\):[\s\S]{15,1200}?(?=\n\n|\Z)|"
    r"(?:Error|Exception|TypeError|ValueError|SyntaxError|ReferenceError|FATAL|panic):\s+[^\n]{5,240})",
    re.MULTILINE,
)


@dataclass
class CodeBlock:
    block_id: int
    turn_index: int
    role: str
    lang: str
    code: str
    group_key: str
    file_hint: Optional[str] = None
    symbols: Set[str] = field(default_factory=set)
    superseded_by: Optional[int] = None
    version_num: int = 1


@dataclass
class ScrubStats:
    original_turns: int = 0
    filler_lines_stripped: int = 0
    code_blocks_total: int = 0
    code_blocks_collapsed: int = 0
    duplicate_errors_collapsed: int = 0


def _norm_code_lines(code: str) -> Set[str]:
    return {
        re.sub(r"\s+", " ", ln.strip())
        for ln in code.splitlines()
        if ln.strip() and not ln.strip().startswith(("#", "//", "/*"))
    }


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _guess_file_hint(code: str, preceding_text: str) -> Optional[str]:
    mh = _FILE_HINT_RE.search(code[:240])
    if mh:
        return mh.group(1).replace("\\", "/").lower()
    # Look at the last 160 chars before the fence
    tail = preceding_text[-160:]
    matches = _PRE_HEADER_FILE_RE.findall(tail)
    if matches:
        return matches[-1].replace("\\", "/").lower()
    return None


def _is_error_like_block(lang: str, code: str) -> bool:
    if lang.lower() in ("traceback", "error", "log", "text", ""):
        if "Traceback (most recent call last)" in code or re.search(r"^[A-Za-z]*Error:", code, re.MULTILINE):
            return True
    return False


def strip_filler_lines(text: str) -> Tuple[str, int]:
    """Remove polite conversational filler lines outside fenced code blocks."""
    removed = 0
    out: List[str] = []
    in_fence = False
    for line in text.splitlines():
        st = line.strip()
        if st.startswith(("```", "~~~")):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        if not st:
            out.append("")
            continue
        # Strip leading filler sentence from a paragraph when followed by real content
        cleaned = re.sub(
            r"^(?:Sure[,!.]?|Certainly[,!.]?|Absolutely[,!.]?|Of course[,!.]?|Great question[,!.]?|Good catch[,!.]?|I apologize[^.!]*[.!]|You're right[,!.]?)\s+",
            "",
            st,
            flags=re.IGNORECASE,
        )
        if cleaned != st:
            removed += 1
            st = cleaned
        if not st or _FILLER_LINE_RE.match(st):
            removed += 1
            continue
        out.append(st)

    # Collapse 3+ blank lines to 1 blank line
    joined = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return joined, removed


def extract_and_dedupe_code(turns: List[ChatTurn]) -> Tuple[List[CodeBlock], Dict[int, str], ScrubStats]:
    """Extract all code blocks, detect superseded drafts, and deduplicate repeated errors."""
    blocks: List[CodeBlock] = []
    error_counts: Dict[str, Tuple[int, int, str]] = {}  # sig -> (count, last_turn, sample)
    stats = ScrubStats(original_turns=len(turns))
    prose_by_turn: Dict[int, str] = {}

    for turn in turns:
        last_end = 0
        prose_parts: List[str] = []
        for m in _FENCE_RE.finditer(turn.content):
            pre = turn.content[last_end : m.start()]
            prose_parts.append(pre)
            lang = m.group(1).strip().lower()
            code = m.group(2).strip()
            last_end = m.end()
            if not code:
                continue

            if _is_error_like_block(lang, code):
                err_sig = re.sub(r"line \d+", "line N", code).strip()[:200]
                err_sig = re.sub(r"\s+", " ", err_sig).lower()
                if err_sig in error_counts:
                    cnt, _, sample = error_counts[err_sig]
                    error_counts[err_sig] = (cnt + 1, turn.index, sample)
                    stats.duplicate_errors_collapsed += 1
                else:
                    error_counts[err_sig] = (1, turn.index, code.splitlines()[-1][:140])
                continue

            stats.code_blocks_total += 1
            fhint = _guess_file_hint(code, pre)
            syms = set(_SYMBOL_RE.findall(code))
            gkey = ""
            if fhint:
                gkey = f"file:{fhint}"
            elif syms:
                gkey = f"sym:{lang}:{','.join(sorted(syms)[:3])}"
            blocks.append(
                CodeBlock(
                    block_id=len(blocks) + 1,
                    turn_index=turn.index,
                    role=turn.role,
                    lang=lang,
                    code=code,
                    group_key=gkey,
                    file_hint=fhint,
                    symbols=syms,
                )
            )
        prose_parts.append(turn.content[last_end:])
        raw_prose = "\n".join(prose_parts)
        cleaned_prose, stripped = strip_filler_lines(raw_prose)
        stats.filler_lines_stripped += stripped
        prose_by_turn[turn.index] = cleaned_prose

    # Group blocks that represent newer drafts of the same file/symbol/snippet
    for i in range(len(blocks)):
        bi = blocks[i]
        lines_i = _norm_code_lines(bi.code)
        for j in range(i + 1, len(blocks)):
            bj = blocks[j]
            if bi.lang and bj.lang and bi.lang != bj.lang:
                continue
            same_file = bool(bi.file_hint and bj.file_hint and bi.file_hint == bj.file_hint)
            shared_syms = len(bi.symbols & bj.symbols)
            sym_match = shared_syms >= 1 and (shared_syms / max(1, min(len(bi.symbols), len(bj.symbols)))) >= 0.5
            sim = _jaccard(lines_i, _norm_code_lines(bj.code))

            if same_file or (sym_match and sim >= 0.25) or (sim >= 0.55 and len(lines_i) >= 3):
                bi.superseded_by = bj.block_id
                bj.version_num = max(bj.version_num, bi.version_num + 1)

    for b in blocks:
        if b.superseded_by is not None:
            stats.code_blocks_collapsed += 1

    # Also deduplicate plain-text repeated error snippets in prose
    seen_prose_err: Set[str] = set()
    for t_idx, prose in list(prose_by_turn.items()):
        for me in _ERROR_BLOCK_RE.finditer(prose):
            sig = re.sub(r"line \d+", "line N", me.group(0))
            sig = re.sub(r"\s+", " ", sig).strip().lower()[:180]
            if sig in seen_prose_err:
                stats.duplicate_errors_collapsed += 1
            else:
                seen_prose_err.add(sig)

    return blocks, prose_by_turn, stats


def extract_decisions_and_dead_ends(
    turns: List[ChatTurn],
    prose_by_turn: Dict[int, str],
) -> Tuple[List[str], List[str]]:
    """Deterministically pull explicit decisions/constraints and failed attempts."""
    decisions: List[str] = []
    dead_ends: List[str] = []
    seen_dec: Set[str] = set()
    seen_dead: Set[str] = set()

    for idx, turn in enumerate(turns):
        prose = prose_by_turn.get(turn.index, "")
        for raw_line in prose.splitlines():
            line = raw_line.strip(" -*>\t")
            if len(line) < 14 or len(line) > 220:
                continue
            low = line.lower()
            if _DECISION_RE.search(line) and low not in seen_dec:
                seen_dec.add(low)
                decisions.append(f"[T{turn.index}] {line}")
            if turn.role == "user" and _DEAD_END_USER_RE.search(line) and low not in seen_dead:
                seen_dead.add(low)
                dead_ends.append(f"[T{turn.index}] {line}")
            elif idx > 0 and turn.role == "assistant" and _DEAD_END_USER_RE.search(line) and "error" in low:
                # Only keep concise root-cause lines, not full trace dumps
                if len(line) <= 140 and low not in seen_dead:
                    seen_dead.add(low)
                    dead_ends.append(f"[T{turn.index}] {line}")

    return decisions[:10], dead_ends[:8]
