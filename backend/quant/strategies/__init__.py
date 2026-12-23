"""
Auto-discovering Registry for Production Quant Strategies.

Every non-private module in `quant/strategies/*.py` exporting:
  - MODEL_ID (str)
  - DISPLAY_NAME (str)
  - DESCRIPTION (str)
  - DEFAULT_CONFIG (dict)
  - CONFIG_SCHEMA (dict)
  - MODEL_CLASS (class)
is automatically discovered and registered in STRATEGIES_REGISTRY.
"""

from __future__ import annotations

import copy
import importlib
import pkgutil
import re
from typing import Any, Dict, List, Optional

STRATEGIES_REGISTRY: Dict[str, Dict[str, Any]] = {}


def _infer_family_and_version(module: Any, model_id: str, display_name: str) -> tuple[str, str]:
    ver = str(getattr(module, "STRATEGY_VERSION", "") or "").strip()
    if not ver:
        m = re.search(r"[_-](v\d+)\b", model_id, re.IGNORECASE) or re.search(r"\b(v\d+)\b", display_name, re.IGNORECASE)
        ver = m.group(1).lower() if m else "v1"

    fam = str(getattr(module, "STRATEGY_FAMILY", "") or "").strip()
    if not fam:
        fam = re.sub(r"\s*\([^)]*\b(v\d+)\b[^)]*\)", "", display_name, flags=re.IGNORECASE).strip()
        fam = re.sub(r"\s*[-:]\s*\bv\d+\b$", "", fam, flags=re.IGNORECASE).strip() or model_id
    return fam, ver


def _discover_strategies() -> None:
    STRATEGIES_REGISTRY.clear()
    for mod_info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if mod_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{mod_info.name}")
        model_id = getattr(module, "MODEL_ID", None)
        model_cls = getattr(module, "MODEL_CLASS", None)
        if not model_id or model_cls is None:
            continue
        display_name = getattr(module, "DISPLAY_NAME", model_id)
        fam, ver = _infer_family_and_version(module, str(model_id), str(display_name))
        STRATEGIES_REGISTRY[model_id] = {
            "model_id": model_id,
            "display_name": display_name,
            "description": getattr(module, "DESCRIPTION", ""),
            "strategy_family": fam,
            "version": ver,
            "default_config": copy.deepcopy(getattr(module, "DEFAULT_CONFIG", {})),
            "config_schema": copy.deepcopy(getattr(module, "CONFIG_SCHEMA", {})),
            "model_class": model_cls,
        }


def list_strategies() -> List[Dict[str, Any]]:
    if not STRATEGIES_REGISTRY:
        _discover_strategies()
    return [
        {
            "model_id": entry["model_id"],
            "display_name": entry["display_name"],
            "description": entry["description"],
            "strategy_family": entry["strategy_family"],
            "version": entry["version"],
            "default_config": copy.deepcopy(entry["default_config"]),
            "config_schema": copy.deepcopy(entry["config_schema"]),
        }
        for entry in STRATEGIES_REGISTRY.values()
    ]


def create_strategy(model_id: str, config: Optional[Dict[str, Any]] = None) -> Any:
    if not STRATEGIES_REGISTRY:
        _discover_strategies()
    entry = STRATEGIES_REGISTRY.get(model_id)
    if not entry:
        raise KeyError(f"Unknown strategy '{model_id}'. Available: {list(STRATEGIES_REGISTRY.keys())}")
    return entry["model_class"](config)


_discover_strategies()

__all__ = ["STRATEGIES_REGISTRY", "list_strategies", "create_strategy"]
