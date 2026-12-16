import unittest

from shadow_v21.simulator import simulate_split

MS = 60 * 1000
BASE = 1_700_000_000_000


def sig(side="BUY"):
    return {"type": side, "entry_price": 100.0, "stop_loss": 99.0,
            "target1": 101.5, "target2": 103.0, "_wait_ms": 6 * 60 * MS,
            "_hold_ms": 48 * 60 * MS}


def candle(minute, o, h, l, c, v=1.0):
    return (BASE + minute * MS, o, h, l, c, v)


class SimulatorTests(unittest.TestCase):
    def test_split_tp2(self):
        rows = [
            candle(0, 100, 100.2, 99.5, 100, 1),
            candle(60, 100.1, 100.5, 99.8, 100.4, 1),
            candle(120, 100.4, 101.6, 100.3, 101.5, 1),
            candle(180, 101.5, 103.1, 101.4, 103, 1),
        ]
        r = simulate_split(rows, BASE, sig())
        self.assertEqual(r["status"], "TP2_HIT")
        self.assertAlmostEqual(r["gross_r"], 2.25)
        self.assertGreater(r["r_multiple"], 2.0)

    def test_sl_first_same_candle(self):
        rows = [
            candle(0, 100, 101.6, 98.8, 100, 1),
        ]
        r = simulate_split(rows, BASE, sig())
        self.assertEqual(r["status"], "SL_HIT")
        self.assertAlmostEqual(r["gross_r"], -1.0)
        self.assertEqual(r["ambiguous_touch"], 1)

    def test_break_even_after_tp1(self):
        rows = [
            candle(0, 100, 100.2, 99.5, 100, 1),
            candle(60, 100.1, 100.5, 99.8, 100.4, 1),
            candle(120, 100.4, 101.6, 100.3, 101.5, 1),
            candle(180, 101.4, 101.5, 99.9, 100.0, 1),
        ]
        r = simulate_split(rows, BASE, sig())
        self.assertEqual(r["status"], "BREAK_EVEN")
        self.assertAlmostEqual(r["gross_r"], 0.75)

    def test_confirm_fail_before_hour(self):
        rows = [
            candle(0, 100, 100.2, 99.5, 100, 1),
            candle(15, 100, 100.1, 98.5, 98.8, 1),
        ]
        r = simulate_split(rows, BASE, sig())
        self.assertEqual(r["status"], "ENTRY_CONFIRM_FAIL")
        self.assertEqual(r["r_multiple"], 0.0)

    def test_sell_split(self):
        s = {"type": "SELL", "entry_price": 100.0, "stop_loss": 101.0,
             "target1": 98.5, "target2": 97.0, "_wait_ms": 6 * 60 * MS,
             "_hold_ms": 48 * 60 * MS}
        rows = [
            candle(0, 100, 100.5, 99.8, 100, 1),
            candle(60, 99.9, 100.2, 99.5, 99.6, 1),
            candle(120, 99.6, 99.7, 98.4, 98.5, 1),
            candle(180, 98.5, 98.6, 96.9, 97.0, 1),
        ]
        r = simulate_split(rows, BASE, s)
        self.assertEqual(r["status"], "TP2_HIT")


if __name__ == "__main__":
    unittest.main()
