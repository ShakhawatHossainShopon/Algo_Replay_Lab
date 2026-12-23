from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from core.config import settings
from core.database import init_db
from core.logger import get_logger
from core.router_registry import register_all_routes
from quant.engine.replay_algo_engine import replay_algo_engine

logger = get_logger("algo_replay_lab.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    replay_algo_engine.start()
    logger.info("Algo Replay Lab started on http://%s:%s", settings.HOST, settings.PORT)
    yield
    replay_algo_engine.stop()
    logger.info("Algo Replay Lab stopped")


app = FastAPI(title="Algo Replay Lab Engine", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_all_routes(app)


@app.get("/health")
def health():
    return {"success": True, "status": "ok", "mode": "HISTORICAL_REPLAY_LAB"}


if __name__ == "__main__":
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=True)
