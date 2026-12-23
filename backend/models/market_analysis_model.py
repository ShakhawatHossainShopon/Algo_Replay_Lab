from typing import Any, Dict, List
from pydantic import BaseModel


class MarketAnalysisMetadata(BaseModel):
    model_id: str
    display_name: str
    description: str
    default_config: Dict[str, Any]
    config_schema: Dict[str, Any]


class MarketAnalysisListResponse(BaseModel):
    success: bool
    data: List[MarketAnalysisMetadata]
    message: str = "OK"
