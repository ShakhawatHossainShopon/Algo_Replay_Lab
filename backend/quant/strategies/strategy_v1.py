"""
Strategy v1 — Frozen Verified Snapshot of `ICT Core Strategy (IDM)` (1:2 R:R)
---------------------------------------------------------------------------
Saved baseline (`BTCUSDm M5` 1M: +101.77%, PF 1.91, 42.5% WR across 40 trades,
hitting $400 profit target cleanly) prior to adding Internal Structure in `strategy_v2`.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from quant.strategies._ict_core_idm_base import (
    CONFIG_SCHEMA as _V1_CONFIG_SCHEMA,
    DEFAULT_CONFIG as _V1_DEFAULT_CONFIG,
    MTF_WARMUP_BARS,
    REQUIRED_TIMEFRAMES,
    IctCoreIdmStrategy,
    build_config as _v1_build_config,
)

MODEL_ID = "strategy_v1"
DISPLAY_NAME = "Strategy v1 (ICT Core IDM)"
DESCRIPTION = (
    "Frozen Strategy v1 baseline: Deduplicated H1/M5 Valid Swing + Displacement FVG "
    "LQ marking -> M5 LQ Swept + MSS 1M immediate entry at 1:2 R:R."
)

DEFAULT_CONFIG: Dict[str, Any] = copy.deepcopy(_V1_DEFAULT_CONFIG)
CONFIG_SCHEMA: Dict[str, Any] = copy.deepcopy(_V1_CONFIG_SCHEMA)


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return _v1_build_config(overrides)


class StrategyV1Strategy(IctCoreIdmStrategy):
    """Frozen Strategy v1 (`ICT Core Strategy (IDM)`) snapshot."""

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS


MODEL_CLASS = StrategyV1Strategy
