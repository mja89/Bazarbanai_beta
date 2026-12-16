import unittest

from shadow_v21.dd_overlay import metrics, select_trades


def trade(ts, r, symbol="BTCUSDT", side="BUY", status="SL_HIT", close=None):
    return {
        "issued_at": ts,
        "closed_at": close or ts,
        "r_multiple": str(r),
        "cost_r": "0.1",
        "ambiguous_touch": "0",
        "symbol": symbol,
        "side": side,
        "status": status,
    }


class OverlayTests(unittest.TestCase):
    def test_a_cooldown_after_three_losses(self):
        rows = [
            trade("2025-01-01T00:00:00Z", -1, close="2025-01-01T01:00:00Z"),
            trade("2025-01-01T02:00:00Z", -1, close="2025-01-01T03:00:00Z"),
            trade("2025-01-01T04:00:00Z", -1, close="2025-01-01T05:00:00Z"),
            trade("2025-01-01T06:00:00Z", 1, close="2025-01-01T07:00:00Z"),
            trade("2025-01-02T04:00:00Z", 1, close="2025-01-02T05:00:00Z"),
            trade("2025-01-02T06:00:00Z", 1, close="2025-01-02T07:00:00Z"),
        ]
        selected, _ = select_trades(rows, "A")
        self.assertEqual(len(selected), 4)
        self.assertEqual(selected[-1]["issued_at"], "2025-01-02T06:00:00Z")

    def test_c_daily_loss_stops_new_trades(self):
        rows = [
            trade("2025-01-01T00:00:00Z", -1.2, close="2025-01-01T01:00:00Z"),
            trade("2025-01-01T02:00:00Z", -1.0, close="2025-01-01T03:00:00Z"),
            trade("2025-01-01T04:00:00Z", 1.0, close="2025-01-01T05:00:00Z"),
            trade("2025-01-02T04:00:00Z", 1.0, close="2025-01-02T05:00:00Z"),
        ]
        selected, _ = select_trades(rows, "C")
        self.assertEqual(len(selected), 3)
        self.assertEqual(selected[-1]["issued_at"], "2025-01-02T04:00:00Z")

    def test_d_blocks_overlapping_symbols(self):
        rows = [
            trade("2025-01-01T00:00:00Z", 1, symbol="BTCUSDT", close="2025-01-01T05:00:00Z"),
            trade("2025-01-01T01:00:00Z", -1, symbol="ETHUSDT", close="2025-01-01T02:00:00Z"),
            trade("2025-01-01T06:00:00Z", 1, symbol="ETHUSDT", close="2025-01-01T07:00:00Z"),
        ]
        selected, _ = select_trades(rows, "D")
        self.assertEqual([t["symbol"] for t in selected], ["BTCUSDT", "ETHUSDT"])
        self.assertEqual(selected[-1]["issued_at"], "2025-01-01T06:00:00Z")

    def test_metrics_and_top10(self):
        rows = [trade("2025-01-01T00:00:00Z", r) for r in (1, 2, -1, 4)]
        m = metrics(rows)
        self.assertEqual(m["trades"], 4)
        self.assertEqual(m["win_rate"], 0.75)
        self.assertAlmostEqual(m["expectancy_R"], 1.5)
        self.assertAlmostEqual(m["top10_profit_share"], 1.0)
        self.assertEqual(m["consecutive_losses_max"], 1)


if __name__ == "__main__":
    unittest.main()
