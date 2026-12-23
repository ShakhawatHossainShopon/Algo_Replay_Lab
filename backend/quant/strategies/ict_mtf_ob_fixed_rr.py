"""
ICT Multi-Timeframe OB + Liquidity Strategy (Fixed 1:3 Risk-to-Reward)
-----------------------------------------------------------------------
Shares the exact zero-lookahead 3-timeframe (`H1` -> `M5` -> `M1`) Order Block,
Liquidity Sweep, M1 MSS1 -> Retrace -> MSS2 + FVG/OB entry & M5 wick SL logic
with `Dynamic Take Profit by Liquidity`, while fixing Take-Profit at exact `1:3` R:R
(`rr_ratio`, default `3.0`).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from quant.strategies._ict_mtf_ob_base import (
    MTF_WARMUP_BARS,
    REQUIRED_TIMEFRAMES,
    IctMtfObLiquidityStrategy,
)

MODEL_ID = "ict_mtf_ob_fixed_rr"
DISPLAY_NAME = "ICT Multi-TF OB + Liquidity (1:3 Fixed R:R)"
DESCRIPTION = (
    "Copy of Dynamic Take Profit by Liquidity with Fixed 1:3 Risk-to-Reward Take-Profit "
    "(H1 OB/Liquidity -> M5 core -> M1 MSS1/Retrace/MSS2 + FVG/OB -> M5 wick SL, Fixed 1:3 TP)."
)

DEFAULT_CONFIG: Dict[str, Any] = {
    "h1_swing_bars": 2,
    "h1_disp_atr_mult": 0.9,
    "m1_swing_bars": 2,
    "poi_expiry_minutes": 180,
    "m5_sl_lookback_bars": 4,
    "atr_period": 14,
    "rr_ratio": 3.0,
    "max_spread_to_sl_pct": 0.20,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "h1_swing_bars", "label": "H1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal left/right bars to confirm H1 BSL/SSL liquidity."},
        {"key": "h1_disp_atr_mult", "label": "H1 Displacement ATRx", "type": "number", "step": 0.1, "min": 0.3, "default": 0.9, "help": "Minimum H1 candle body/ATR multiple to form an H1 Order Block."},
        {"key": "m1_swing_bars", "label": "M1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal left/right bars on M1 to detect MSS 1."},
        {"key": "poi_expiry_minutes", "label": "POI Window (Min)", "type": "integer", "step": 15, "min": 30, "default": 180, "help": "Max minutes after hitting H1 OB/Liquidity to complete M1 MSS sequence."},
        {"key": "m5_sl_lookback_bars", "label": "M5 SL Wick Lookback", "type": "integer", "step": 1, "min": 2, "default": 4, "help": "Recent closed M5 bars inspected for OB/FVG and lower/upper wick SL."},
        {"key": "atr_period", "label": "ATR Period", "type": "integer", "step": 1, "min": 5, "default": 14, "help": "Wilder ATR period."},
        {"key": "rr_ratio", "label": "Fixed Risk-to-Reward (1:X)", "type": "number", "step": 0.1, "min": 0.5, "default": 3.0, "help": "Fixed Take-Profit multiplier (default 1:3 R:R)."},
        {"key": "max_spread_to_sl_pct", "label": "Max Spread / SL Ratio", "type": "number", "step": 0.01, "min": 0.01, "default": 0.20, "help": "Skip entry if live spread exceeds this ratio of SL distance."},
    ]
}


def build_fixed_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if overrides:
        for k, v in overrides.items():
            if v is not None and k in cfg:
                if isinstance(cfg[k], int) and not isinstance(cfg[k], bool):
                    cfg[k] = int(v)
                else:
                    cfg[k] = float(v)
    return cfg


class IctMtfObFixedRrStrategy(IctMtfObLiquidityStrategy):
    """Same H1/M5/M1 ICT entry & M5 wick/OB SL engine with fixed 1:3 Risk-to-Reward TP."""

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(config)
        self.cfg = build_fixed_config(config)

    def _compute_tp(self, direction: str, entry: float, sl_dist: float) -> Optional[float]:
        rr = float(self.cfg["rr_ratio"])
        return round(entry + rr * sl_dist, 6) if direction == "BUY" else round(entry - rr * sl_dist, 6)


MODEL_CLASS = IctMtfObFixedRrStrategy
