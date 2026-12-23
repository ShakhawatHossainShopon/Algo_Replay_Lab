from fastapi import APIRouter, Query
from controllers import mt5_controller

router = APIRouter(prefix="/api/mt5", tags=["MT5 Read-Only"])


@router.get("/account")
def account():
    return mt5_controller.get_account()


@router.get("/symbols")
def symbols(limit: int = Query(default=250, ge=1, le=500)):
    return mt5_controller.get_symbols(limit=limit)
