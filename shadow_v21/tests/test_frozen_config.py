import json
import os
import unittest


class FrozenConfigTests(unittest.TestCase):
    def test_frozen_id_and_overlay(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(base, "frozen_config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual(cfg["frozen_id"], "crypto_breakout_retest_v2.1_shadow")
        self.assertEqual(cfg["overlay"]["name"], "A+C+D")
        self.assertFalse(cfg["queue_enabled"])
        self.assertFalse(cfg["production_orders"])
        self.assertEqual(cfg["source_commit"], "981458bd406a2810463d802886138c0608b476aa")


if __name__ == "__main__":
    unittest.main()
