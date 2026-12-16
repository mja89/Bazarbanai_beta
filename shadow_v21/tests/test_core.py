import unittest

from shadow_v21.core import LevelError, assert_levels_unchanged, finalize_levels


def buy_candidate():
    return {
        "type": "BUY",
        "entry_price": 100.0,
        "stop_loss": 98.0,
        "target1": 103.0,
        "target2": 106.0,
    }


class FinalizeLevelsTests(unittest.TestCase):
    def test_freezes_valid_levels_without_mutating_input(self):
        src = buy_candidate()
        out = finalize_levels(src, "1h", atr=1.0)
        self.assertTrue(out["_levels_frozen"])
        self.assertEqual(src["entry_price"], 100.0)
        self.assertNotIn("_levels_frozen", src)
        self.assertEqual(out["_risk"], 2.0)

    def test_rejects_stop_inside_one_atr(self):
        src = buy_candidate()
        src["stop_loss"] = 99.2
        with self.assertRaisesRegex(LevelError, "MIN_SL_ATR"):
            finalize_levels(src, "1h", atr=1.0)

    def test_rejects_stop_above_tf_max(self):
        src = buy_candidate()
        src["stop_loss"] = 97.0
        with self.assertRaisesRegex(LevelError, "SL_MAX_PCT"):
            finalize_levels(src, "1h", atr=1.0)

    def test_rejects_bad_tp_order(self):
        src = buy_candidate()
        src["target2"] = 102.0
        with self.assertRaisesRegex(LevelError, "INVALID_TP_ORDER"):
            finalize_levels(src, "1h", atr=1.0)

    def test_detects_later_level_mutation(self):
        frozen = finalize_levels(buy_candidate(), "1h", atr=1.0)
        changed = dict(frozen, stop_loss=97.5)
        with self.assertRaisesRegex(LevelError, "LEVEL_CHANGED_STOP_LOSS"):
            assert_levels_unchanged(frozen, changed)


if __name__ == "__main__":
    unittest.main()


class AdvisoryOnlyTests(unittest.TestCase):
    def test_hold_never_blocks_emission(self):
        from shadow_v21.core import advisory_only
        signal = buy_candidate()
        out, row, emit = advisory_only(signal, {"action": "HOLD", "reason": "x"},
                                       "crypto_futures", "BTC/USDT", "1h", 1.0)
        self.assertTrue(emit)
        self.assertEqual(out, signal)
        self.assertEqual(row["action"], "HOLD")
        self.assertEqual(row["model"], "signal_ai")

    def test_buy_decision_does_not_mutate_signal(self):
        from shadow_v21.core import advisory_only
        signal = buy_candidate()
        out, _row, emit = advisory_only(signal, {"action": "BUY", "score": 6},
                                        "crypto_futures", "BTC/USDT", "1h", 1.0)
        self.assertTrue(emit)
        self.assertEqual(out, signal)


class FixedRiskSizeTests(unittest.TestCase):
    def test_size_depends_only_on_stop_distance(self):
        from shadow_v21.core import fixed_risk_size
        a = fixed_risk_size(100.0, 98.0, risk_pct=0.25)
        b = fixed_risk_size(100.0, 98.0, risk_pct=0.25)
        self.assertEqual(a, b)
        self.assertNotIn("confidence", a)
        self.assertAlmostEqual(a["size_pct"], 12.5)

    def test_size_is_capped(self):
        from shadow_v21.core import fixed_risk_size
        out = fixed_risk_size(100.0, 99.9, risk_pct=0.25, max_size_pct=50.0)
        self.assertTrue(out["capped"])
        self.assertEqual(out["size_pct"], 50.0)

    def test_invalid_stop_rejected(self):
        from shadow_v21.core import fixed_risk_size
        with self.assertRaisesRegex(LevelError, "INVALID_SL_DISTANCE"):
            fixed_risk_size(100.0, 100.0)


class SourceGuardTests(unittest.TestCase):
    def test_lbank_primary_allowed(self):
        from shadow_v21.core import source_guard
        row = source_guard("lbank", False, "BTCUSDT", "c1")
        self.assertEqual(row["action"], "ALLOW")

    def test_fallback_blocks_cycle(self):
        from shadow_v21.core import SourceError, source_guard
        with self.assertRaisesRegex(SourceError, "DATA_SOURCE_FALLBACK"):
            source_guard("lbank", True, "BTCUSDT", "c1")

    def test_non_lbank_blocks_cycle(self):
        from shadow_v21.core import SourceError, source_guard
        with self.assertRaisesRegex(SourceError, "DATA_SOURCE_FALLBACK"):
            source_guard("binance", False, "BTCUSDT", "c1")


class SameCandleTests(unittest.TestCase):
    def test_sl_wins_over_tp(self):
        from shadow_v21.core import resolve_same_candle
        out = resolve_same_candle(sl_hit=True, tp_hit=True)
        self.assertEqual(out["exit"], "SL")
        self.assertTrue(out["ambiguous"])

    def test_entry_and_sl_resolve_to_sl(self):
        from shadow_v21.core import resolve_same_candle
        out = resolve_same_candle(sl_hit=True, entry_touch=True)
        self.assertEqual(out["exit"], "SL")
        self.assertTrue(out["ambiguous"])

    def test_tp_only(self):
        from shadow_v21.core import resolve_same_candle
        out = resolve_same_candle(tp_hit=True)
        self.assertEqual(out["exit"], "TP")
        self.assertFalse(out["ambiguous"])


class RouteTests(unittest.TestCase):
    def test_breakout_is_allowed_without_queue(self):
        from shadow_v21.core import route_allowed
        self.assertEqual(route_allowed("breakout_retest", False), (True, "ALLOWED"))

    def test_disabled_engines(self):
        from shadow_v21.core import route_allowed
        for engine in ("volume_absorption", "squeeze_order_block"):
            self.assertEqual(route_allowed(engine, False), (False, "ENGINE_DISABLED"))

    def test_queue_is_disabled(self):
        from shadow_v21.core import route_allowed
        self.assertEqual(route_allowed("breakout_retest", True), (False, "QUEUE_DISABLED"))


class ExactAtrFloorTests(unittest.TestCase):
    def test_exact_one_atr_stop_is_allowed(self):
        from shadow_v21.core import finalize_levels
        sig = {"type": "SELL", "entry_price": 58803.04,
               "stop_loss": 58803.04 + 434.93380316,
               "target1": 58803.04 - 1.5 * 434.93380316,
               "target2": 58803.04 - 3.0 * 434.93380316}
        out = finalize_levels(sig, "1h", 434.93380316)
        self.assertTrue(out["_levels_frozen"])
