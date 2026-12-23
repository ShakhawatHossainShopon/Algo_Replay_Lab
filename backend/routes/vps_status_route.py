import time
from datetime import datetime, timezone
from fastapi import APIRouter
from services.mt5_service import mt5_service

router = APIRouter(prefix="/api/vps", tags=["Replay Lab Status"])


@router.get("/status")
def get_replay_lab_status():
    ok, err = mt5_service.ensure_initialized()
    now_u = int(time.time())
    return {
        "success": True,
        "data": {
            "status": "ONLINE",
            "computed_state": "ONLINE",
            "raw_vps_status": "ONLINE",
            "state_code": "ACTIVE",
            "last_heartbeat_unix": now_u,
            "offline_seconds": 0,
            "mode": "HISTORICAL_REPLAY_LAB",
            "mt5_connected": bool(ok),
            "mt5_error": None if ok else err,
            "mt5_account_mode": "REPLAY",
            "mt5_connection": {
                "connected": bool(ok),
                "balance_usd": 10000.0,
                "account_mode": "REPLAY",
            },
            "server_time_utc": datetime.now(timezone.utc).isoformat(),
            "heartbeat": {
                "alive": True,
                "age_seconds": 0,
                "status": "ONLINE",
            },
        },
        "message": "Algo Replay Lab online",
    }
