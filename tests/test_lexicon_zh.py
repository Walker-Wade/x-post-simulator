import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from x_post_simulator.lexicon_zh import HYPE, TOPICS, VERIFY, chinese_notes


def _detail(notes, kind):
    return next((note.evidence for note in notes if note.tag == kind), "")


class LexiconTests(unittest.TestCase):
    def test_words_are_unique_ignoring_case(self):
        for group in (TOPICS, HYPE, VERIFY):
            lowered = [word.lower() for word in group]
            self.assertEqual(len(lowered), len(set(lowered)))

    def test_hype_hit_is_listed_once(self):
        notes = chinese_notes("这个工具 yyds，真的 YYDS")
        self.assertEqual(_detail(notes, "zh_hype").count("YYDS"), 1)

    def test_full_width_percent_needs_a_check(self):
        notes = chinese_notes("成本降了 40％")
        self.assertIn("%", _detail(notes, "zh_needs_verification"))

    def test_saved_phrase_is_not_listed_twice(self):
        notes = chinese_notes("这样做节省了不少时间")
        self.assertEqual(_detail(notes, "zh_needs_verification").count("省了"), 1)

    def test_agent_topic_is_context_only(self):
        notes = chinese_notes("用智能体跑本地工作流")
        self.assertIn("智能体", _detail(notes, "zh_topic"))
        self.assertEqual(_detail(notes, "zh_hype"), "")


if __name__ == "__main__":
    unittest.main()
