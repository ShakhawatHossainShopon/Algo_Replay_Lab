from fastapi import APIRouter
from controllers import market_analysis_controller

router = APIRouter(prefix="/api/market-analysis", tags=["Market Analysis"])


@router.get("")
def list_all_market_analysis():
    return market_analysis_controller.get_market_analysis_models()


@router.get("/{model_id}")
def get_single_market_analysis(model_id: str):
    return market_analysis_controller.get_market_analysis_by_id(model_id)
