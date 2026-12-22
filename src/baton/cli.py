"""CLI for Baton — 0-token lossless AI chat-to-handoff scrubber."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import List, Optional

from . import __version__
from .cartridge import build_cartridge


def _read_input(file_arg: Optional[str]) -> str:
    if file_arg:
        return pathlib.Path(file_arg).read_text(encoding="utf-8", errors="replace")
    return sys.stdin.read().lstrip("\ufeff")


def _cmd_pack(args: argparse.Namespace) -> int:
    res = build_cartridge(_read_input(args.file))
    if args.format == "json":
        out = json.dumps(res.to_dict(), indent=2)
    else:
        out = res.cartridge_markdown
    if args.out:
        pathlib.Path(args.out).write_text(out, encoding="utf-8")
        print(
            f"Wrote {args.out} | est. {res.original_tokens_est:,} -> {res.cartridge_tokens_est:,} tokens "
            f"({res.savings_pct:.1f}% smaller, 0 LLM tokens used)"
        )
    else:
        sys.stdout.write(out)
        if not args.quiet:
            print(
                f"\n--- Baton: est. {res.original_tokens_est:,} -> {res.cartridge_tokens_est:,} tok "
                f"({res.savings_pct:.1f}% smaller) | {res.stats.code_blocks_collapsed} superseded draft(s), "
                f"{res.stats.filler_lines_stripped} filler line(s), "
                f"{res.stats.duplicate_errors_collapsed} dup error(s) collapsed ---",
                file=sys.stderr,
            )
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    res = build_cartridge(_read_input(args.file))
    print(f"Turns parsed:               {res.stats.original_turns}")
    print(f"Original (est. tokens):     {res.original_tokens_est:,}")
    print(f"Cartridge (est. tokens):    {res.cartridge_tokens_est:,}")
    print(f"Reduction:                  {res.savings_pct:.1f}% (0 LLM tokens used)")
    print(f"Superseded drafts collapsed:{res.stats.code_blocks_collapsed}/{res.stats.code_blocks_total}")
    print(f"Filler lines stripped:      {res.stats.filler_lines_stripped}")
    print(f"Duplicate errors collapsed: {res.stats.duplicate_errors_collapsed}")
    for note in res.collapsed_summary:
        print(f"  - {note}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="baton",
        description="Zero-token lossless AI chat-to-handoff scrubber for switching LLMs mid-chat.",
    )
    p.add_argument("--version", action="version", version=f"baton {__version__}")
    sub = p.add_subparsers(dest="cmd")

    p_pack = sub.add_parser("pack", help="Compile a chat transcript/export into a handoff cartridge.")
    p_pack.add_argument("file", nargs="?", help="Chat file path (defaults to stdin).")
    p_pack.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p_pack.add_argument("-o", "--out", help="Write cartridge to a file.")
    p_pack.add_argument("-q", "--quiet", action="store_true")
    p_pack.set_defaults(func=_cmd_pack)

    p_stats = sub.add_parser("stats", help="Show compression & deduplication stats.")
    p_stats.add_argument("file", nargs="?", help="Chat file path (defaults to stdin).")
    p_stats.set_defaults(func=_cmd_stats)

    p_ver = sub.add_parser("version", help="Print Baton version.")
    p_ver.set_defaults(func=lambda _a: (print(f"baton {__version__}"), 0)[1])
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return int(args.func(args))
