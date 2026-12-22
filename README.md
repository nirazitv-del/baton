# Baton

**0-token lossless AI chat-to-handoff scrubber. Hit your free-tier limit? Pass the baton, not the bloat.**

[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-34d399)](#)
[![LLM Tokens](https://img.shields.io/badge/LLM_tokens-0-a78bfa)](#)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](#)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)
[![Live Demo](https://img.shields.io/badge/demo-live-38bdf8)](https://nirazitv-del.github.io/baton/)

Raw chat exporters dump **everything** — including 5 outdated drafts of the same file, *"Sure! Great question!"* filler, and repeated tracebacks. Pasting that into another LLM blows your new free quota and confuses the model with stale code.

**Baton** deterministically compiles any ChatGPT, Claude, Gemini, or DeepSeek transcript (Markdown or JSON export) into a compact handoff cartridge — **0 API calls, 0 LLM tokens, 0 dependencies**.

> **[Try the 100% client-side live demo →](https://nirazitv-del.github.io/baton/)**

---

## Real Measured Output

```text
$ python bin/baton.py stats examples/bloated-chat.md

Turns parsed:               7
Original (est. tokens):     1,080
Cartridge (est. tokens):    558
Reduction:                  48.3% (0 LLM tokens used)
Superseded drafts collapsed:2/3
Filler lines stripped:      10
Duplicate errors collapsed: 1
  - Collapsed 2 earlier draft(s) of `auth.py` -> kept final version (T6)
```

*Savings grow higher on long 20–40 turn debugging chats with multiple full-file rewrites. Token counts use the standard `len(text) / 4` estimate.*

---

## What Baton Does (Deterministically, in 0 Tokens)
- **Superseded code-block deduplication:** Matches drafts by file-header hints, symbols, and Jaccard line overlap — keeps only the final version.
- **Assistant filler & apology stripping:** Drops conversational padding outside code fences (never alters code blocks).
- **Duplicate traceback collapsing:** Deduplicates repeated error blocks.
- **Structured cartridge sections:** Emits `GOAL`, `DECISIONS & CONSTRAINTS`, `DEAD ENDS (DO NOT REPEAT)`, `FINAL CODE STATE`, and `NEXT TASK`.
- **Multi-format parser:** Handles Markdown headings (`### User` / `### Assistant`), `You:` / `ChatGPT:` transcripts, OpenAI `messages` JSON, Claude `chat_messages` JSON, and ChatGPT `mapping` exports.

---

## Quick Start

```bash
git clone https://github.com/nirazitv-del/baton.git
cd baton

# Pack a chat export into a handoff cartridge
python bin/baton.py pack examples/bloated-chat.md -o handoff.md

# Or pipe from clipboard / stdin
cat chat.md | python bin/baton.py pack --quiet

# Stats or JSON output
python bin/baton.py stats examples/bloated-chat.md
python bin/baton.py pack examples/bloated-chat.md --format json
```

Or install globally:

```bash
pip install .
baton pack chat.md -o handoff.md
```

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
