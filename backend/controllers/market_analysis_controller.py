from typing import Any, Dict
from services.market_analysis_service import market_analysis_service


def get_market_analysis_models() -> Dict[str, Any]:
    try:
        models = market_analysis_service.list_models()
        return {"success": True, "data": models, "message": "Market analysis indicators retrieved"}
    except Exception as exc:
        return {"success": False, "data": [], "message": str(exc)}


def get_market_analysis_by_id(model_id: str) -> Dict[str, Any]:
    try:
        model = market_analysis_service.get_model(model_id)
        if not model:
            return {"success": False, "data": None, "message": f"Market analysis '{model_id}' not found"}
        return {"success": True, "data": model, "message": "Market analysis retrieved"}
    except Exception as exc:
        return {"success": False, "data": None, "message": str(exc)}
