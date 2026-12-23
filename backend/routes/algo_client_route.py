from typing import Any, Dict
from fastapi import APIRouter, Body, HTTPException
from quant.engine.replay_algo_engine import replay_algo_engine

router = APIRouter(prefix="/api/algo-clients", tags=["Algo Replay Clients"])


@router.get("")
def list_all_algo_clients():
    return {"success": True, "data": replay_algo_engine.list_clients(), "message": "Replay algo clients retrieved"}


@router.get("/analytics")
def algo_clients_analytics():
    return {"success": True, "data": replay_algo_engine.get_analytics(), "message": "Replay analytics retrieved"}


@router.post("")
def create_algo_client(payload: Dict[str, Any] = Body(...)):
    try:
        client = replay_algo_engine.create_client(payload)
        return {
            "success": True,
            "data": {"client": client, "live_balance_usd": 10000.0, "mt5_account_mode": "REPLAY"},
            "message": "Replay Algo Client created and loaded",
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{client_id}")
def get_single_algo_client(client_id: int):
    snap = replay_algo_engine.build_client_snapshot(client_id)
    if not snap:
        raise HTTPException(status_code=404, detail=f"Client #{client_id} not found")
    lst = replay_algo_engine.list_clients()
    return {
        "success": True,
        "data": {
            "client": snap,
            "live_balance_usd": lst["live_balance_usd"],
            "algo_budget": lst["algo_budget"],
            "algo_budget_used": lst["algo_budget_used"],
            "algo_budget_remaining": lst["algo_budget_remaining"],
            "total_allocated_valuation": lst["total_allocated_valuation"],
            "total_starting_allocated": lst["total_starting_allocated"],
            "remaining_unallocated": lst["remaining_unallocated"],
            "mt5_account_mode": "REPLAY",
        },
        "message": "Client snapshot retrieved",
    }


@router.post("/{client_id}/action")
def trigger_client_action(client_id: int, payload: Dict[str, Any] = Body(...)):
    action = str(payload.get("action") or "").strip()
    ok, msg, snap = replay_algo_engine.handle_action(client_id, action, payload)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "success": True,
        "data": {"client": snap, "mt5_account_mode": "REPLAY"},
        "message": msg,
    }


@router.post("/{client_id}/config")
def update_client_config(client_id: int, payload: Dict[str, Any] = Body(...)):
    try:
        snap = replay_algo_engine.update_config(client_id, payload)
        return {"success": True, "data": snap, "message": "Client config updated & replay reset"}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/{client_id}")
def delete_algo_client(client_id: int):
    deleted = replay_algo_engine.delete_client(client_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Client #{client_id} not found")
    return {"success": True, "data": {"deleted": True, "client_id": client_id}, "message": "Client deleted"}
