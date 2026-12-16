import json
import os

FROZEN_ID = "crypto_breakout_retest_v2.1_shadow"
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "frozen_config.json")


def load_frozen(path=None):
    with open(path or DEFAULT_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    if cfg.get("frozen_id") != FROZEN_ID:
        raise ValueError("unexpected frozen_id")
    if cfg.get("production_orders") or cfg.get("trading_api"):
        raise ValueError("shadow config must not trade")
    return cfg
