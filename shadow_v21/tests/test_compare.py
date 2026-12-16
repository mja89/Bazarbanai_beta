import unittest

from shadow_v21.compare import compare_live, kill_decision


def row(ts="2026-12-06T00:00:00Z", side="BUY", entry=100, atr=2):
    return {"symbol": "BTCUSDT", "issued_at": ts, "side": side,
            "entry": entry, "stop": 99, "tp1": 101.5, "tp2": 103, "atr": atr}


class CompareTests(unittest.TestCase):
    def test_match_with_tolerance(self):
        c = compare_live([row(entry=100.0)], [row(entry=100.09)])
        self.assertEqual(c["matched"], 1)
        self.assertEqual(c["match_rate"], 1.0)

    def test_level_change(self):
        c = compare_live([row(entry=100.0)], [row(entry=101.0)])
        self.assertEqual(c["level_mismatch"], 1)
        self.assertEqual(c["match_rate"], 0.0)

    def test_duplicate(self):
        c = compare_live([row(), row()], [row()])
        self.assertEqual(c["duplicates"], 1)

    def test_kill_thresholds(self):
        report = {
            "compare": {"match_rate": 0.95, "level_mismatch": 0,
                        "duplicates": 0, "live_only": 0, "replay_only": 0},
            "stale": False,
            "closed_metrics": {"max_DD_R": 8.1, "consecutive_losses_max": 6},
        }
        self.assertEqual(kill_decision(report), ["DRAWDOWN_GT_8R", "SIX_LOSSES"])


if __name__ == "__main__":
    unittest.main()
