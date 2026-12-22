"""Unit tests for Baton 0-token chat-to-handoff scrubber."""

from __future__ import annotations

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from baton.cartridge import build_cartridge  # noqa: E402
from baton.parser import parse_chat  # noqa: E402
from baton.scrubber import strip_filler_lines  # noqa: E402


class TestBaton(unittest.TestCase):
    def test_parse_markdown_and_json_exports(self) -> None:
        md = "### User\nBuild X\n\n### Assistant\nSure!\n```py\nprint(1)\n```\n"
        turns = parse_chat(md)
        self.assertEqual(len(turns), 2)
        self.assertEqual((turns[0].role, turns[1].role), ("user", "assistant"))

        openai_json = json.dumps([{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}])
        self.assertEqual(len(parse_chat(openai_json)), 2)

        claude_json = json.dumps({"chat_messages": [{"sender": "human", "text": "Goal"}, {"sender": "assistant", "text": "Done"}]})
        self.assertEqual(len(parse_chat(claude_json)), 2)

        chatgpt_map = json.dumps(
            {
                "mapping": {
                    "n1": {"message": {"author": {"role": "user"}, "create_time": 1, "content": {"parts": ["First"]}}},
                    "n2": {"message": {"author": {"role": "assistant"}, "create_time": 2, "content": {"parts": ["Second"]}}},
                }
            }
        )
        t_map = parse_chat(chatgpt_map)
        self.assertEqual([t.content for t in t_map], ["First", "Second"])

    def test_filler_stripper_preserves_code(self) -> None:
        raw = "Sure! Great question!\nActual note.\n```\nSure! do not strip inside code\n```\nHope this helps!"
        cleaned, count = strip_filler_lines(raw)
        self.assertGreaterEqual(count, 2)
        self.assertIn("Actual note.", cleaned)
        self.assertIn("Sure! do not strip inside code", cleaned)
        self.assertNotIn("Hope this helps!", cleaned)

    def test_bloated_chat_collapses_drafts_and_shrinks(self) -> None:
        sample = (ROOT / "examples" / "bloated-chat.md").read_text(encoding="utf-8")
        res = build_cartridge(sample)
        self.assertEqual(res.stats.code_blocks_total, 3)
        self.assertEqual(res.stats.code_blocks_collapsed, 2)
        self.assertGreaterEqual(res.stats.duplicate_errors_collapsed, 1)
        self.assertGreater(res.savings_pct, 40.0)
        self.assertIn("hmac.compare_digest", res.cartridge_markdown)
        self.assertNotIn('base64.urlsafe_b64decode(payload + "==")', res.cartridge_markdown)
        self.assertIn("leeway_seconds", res.cartridge_markdown)
        self.assertTrue(any("dead" in sec.lower() or "didn't work" in sec.lower() for sec in res.dead_ends))

    def test_json_output_structure(self) -> None:
        res = build_cartridge("User: Fix auth\nAssistant: Sure!\n```python\n# file: a.py\ndef f(): return 1\n```\nUser: Make it 2\nAssistant: Okay!\n```python\n# file: a.py\ndef f(): return 2\n```")
        d = res.to_dict()
        self.assertEqual(d["llm_tokens_used"], 0)
        self.assertEqual(d["stats"]["code_blocks_collapsed"], 1)
        self.assertIn("return 2", d["cartridge_markdown"])
        self.assertNotIn("return 1", d["cartridge_markdown"])

    def test_empty_input_safe(self) -> None:
        res = build_cartridge("")
        self.assertEqual(res.original_tokens_est, 0)
        self.assertEqual(res.savings_pct, 0.0)


if __name__ == "__main__":
    unittest.main()
