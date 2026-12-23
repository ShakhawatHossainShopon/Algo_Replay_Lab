"""
EMA Pullback + Market Structure + MSS (less_dd)
---------------------------------------------
Low-drawdown profile of `ema_pullback_ms_mss`:
  - `strict_bos_only = 1`: trades only after confirmed M5 BOS continuation (skips CHoCH reversals)
  - `allow_mss_5m = 0`: requires strict M1 Market Structure Shift (`MSS 1M`) confirmation
  - `use_swing_sl = 1`: Swing/MSS extreme SL bounded by 1.0x-3.0x ATR with 1:2 Risk-to-Reward
  - `h1_align_mode = 1` + `require_m5_bos = 1` + D1 Daily Bias
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from quant.strategies import ema_pullback_ms_mss as _base
from quant.strategies.ema_pullback_ms_mss import (
    MTF_WARMUP_BARS,
    REQUIRED_TIMEFRAMES,
    EmaPullbackMsMssStrategy,
)

MODEL_ID = "ema_pullback_ms_mss_less_dd"
DISPLAY_NAME = "EMA Pullback + Market Structure + MSS (less_dd)"
DESCRIPTION = (
    "Low-drawdown variant of EMA Pullback + Market Structure + MSS: "
    "enforces strict M5 BOS + M1 MSS + Swing SL + D1 Daily Bias (1:2 R:R)."
)

DEFAULT_CONFIG: Dict[str, Any] = {
    **_base.DEFAULT_CONFIG,
    "strict_bos_only": 1,
    "allow_mss_5m": 0,
    "use_swing_sl": 1,
    "rr_ratio": 2.0,
}

CONFIG_SCHEMA: Dict[str, Any] = copy.deepcopy(_base.CONFIG_SCHEMA)
for _f in CONFIG_SCHEMA.get("fields", []):
    if _f.get("key") in DEFAULT_CONFIG:
        _f["default"] = DEFAULT_CONFIG[_f["key"]]


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_CONFIG)
    if overrides:
        merged.update(overrides)
    return _base.build_config(merged)


class EmaPullbackMsMssLessDdStrategy(EmaPullbackMsMssStrategy):
    MODEL_ID = MODEL_ID
    DISPLAY_NAME = DISPLAY_NAME
    DESCRIPTION = DESCRIPTION
    model_id = MODEL_ID
    display_name = DISPLAY_NAME
    description = DESCRIPTION
    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(build_config(config))


MODEL_CLASS = EmaPullbackMsMssLessDdStrategy
