from typing import Any, Dict, List, Optional
from quant.indicators import create_indicator, list_indicators


class MarketAnalysisService:
    def list_models(self) -> List[Dict[str, Any]]:
        return list_indicators()

    def get_model(self, model_id: str) -> Optional[Dict[str, Any]]:
        for m in list_indicators():
            if m["model_id"] == model_id:
                return m
        return None

    def instantiate(self, model_id: str, config: Optional[Dict[str, Any]] = None) -> Any:
        return create_indicator(model_id, config)


market_analysis_service = MarketAnalysisService()
