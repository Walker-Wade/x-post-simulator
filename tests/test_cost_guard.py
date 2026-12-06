import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.cost import caps_from_env, decide, estimate_usd, record  # noqa: E402


class CostGuardTests(unittest.TestCase):
    def test_environment_cannot_raise_caps(self) -> None:
        with mock.patch.dict(os.environ, {"XPOST_PROBE_CAP_USD": "10", "XPOST_STOP_USD": "99"}):
            caps = caps_from_env()
        self.assertEqual(caps.probe, Decimal("0.25"))
        self.assertEqual(caps.stop, Decimal("3.00"))
        self.assertTrue(caps.raise_ignored)

    def test_environment_can_lower_caps(self) -> None:
        with mock.patch.dict(os.environ, {"XPOST_PROBE_CAP_USD": "0.05", "XPOST_STOP_USD": "0.10"}):
            caps = caps_from_env()
        self.assertEqual(caps.probe, Decimal("0.05"))
        self.assertEqual(caps.stop, Decimal("0.10"))
        self.assertFalse(caps.raise_ignored)

    def test_probe_cap_blocks_a_huge_prompt(self) -> None:
        decision = decide(2_000_000, Decimal("0"))
        self.assertFalse(decision.allow)
        self.assertGreater(decision.estimated_usd, Decimal("0.25"))

    def test_cumulative_stop_blocks_before_a_new_probe(self) -> None:
        decision = decide(400, Decimal("3.00"))
        self.assertFalse(decision.allow)
        self.assertEqual(decision.output_tokens, 0)

    def test_small_draft_is_inside_the_cap(self) -> None:
        decision = decide(800, Decimal("0"))
        self.assertTrue(decision.allow)
        self.assertLess(decision.estimated_usd, Decimal("0.25"))
        self.assertGreater(estimate_usd(800, decision.output_tokens), Decimal("0"))

    def test_record_is_monotonic(self) -> None:
        path = ROOT / ".xpost-test-ledger.json"
        if path.exists():
            path.unlink()
        try:
            first = record(path, Decimal("0.10"), "test", "xai_api")
            second = record(path, Decimal("0.20"), "test", "xai_api")
            self.assertEqual(first.cumulative_usd, Decimal("0.100000"))
            self.assertEqual(second.cumulative_usd, Decimal("0.300000"))
            self.assertEqual(second.probes, 2)
        finally:
            if path.exists():
                path.unlink()


if __name__ == "__main__":
    unittest.main()
