"""
Auto-discovering Registry for Market Analysis & Drawing Indicator Templates.

Every non-private module in `quant/indicators/*.py` exporting:
  - MODEL_ID (str)
  - DISPLAY_NAME (str)
  - DESCRIPTION (str)
  - DEFAULT_CONFIG (dict)
  - CONFIG_SCHEMA (dict)
  - MODEL_CLASS (class)
is automatically discovered and registered in INDICATORS_REGISTRY.
"""

from __future__ import annotations

import copy
import importlib
import pkgutil
from typing import Any, Dict, List, Optional

INDICATORS_REGISTRY: Dict[str, Dict[str, Any]] = {}


def _discover_indicators() -> None:
    INDICATORS_REGISTRY.clear()
    for mod_info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if mod_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{mod_info.name}")
        model_id = getattr(module, "MODEL_ID", None)
        model_cls = getattr(module, "MODEL_CLASS", None)
        if not model_id or model_cls is None:
            continue
        INDICATORS_REGISTRY[model_id] = {
            "model_id": model_id,
            "display_name": getattr(module, "DISPLAY_NAME", model_id),
            "description": getattr(module, "DESCRIPTION", ""),
            "default_config": copy.deepcopy(getattr(module, "DEFAULT_CONFIG", {})),
            "config_schema": copy.deepcopy(getattr(module, "CONFIG_SCHEMA", {})),
            "required_timeframes": list(getattr(module, "REQUIRED_TIMEFRAMES", []) or []),
            "model_class": model_cls,
        }


def list_indicators() -> List[Dict[str, Any]]:
    _discover_indicators()
    return [
        {
            "model_id": entry["model_id"],
            "display_name": entry["display_name"],
            "description": entry["description"],
            "default_config": copy.deepcopy(entry["default_config"]),
            "config_schema": copy.deepcopy(entry["config_schema"]),
            "required_timeframes": list(entry.get("required_timeframes") or []),
        }
        for entry in INDICATORS_REGISTRY.values()
    ]


def create_indicator(model_id: str, config: Optional[Dict[str, Any]] = None) -> Any:
    if model_id not in INDICATORS_REGISTRY:
        _discover_indicators()
    entry = INDICATORS_REGISTRY.get(model_id)
    if not entry:
        raise KeyError(f"Unknown market analysis indicator '{model_id}'. Available: {list(INDICATORS_REGISTRY.keys())}")
    return entry["model_class"](config)


_discover_indicators()

__all__ = ["INDICATORS_REGISTRY", "list_indicators", "create_indicator"]
