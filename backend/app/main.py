"""FastAPI 앱 진입점. 실행: backend 폴더에서 `uvicorn app.main:app --port 8000`."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config, db, errors
from .services import recovery
from .routers import agent_tools, approvals, assistant, customer_api, auth_api, clock_api, dev, internal, inquiries, notifications, orders


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.check_required()
    db.init_db()
    recovery.recover_interrupted()
    yield


app = FastAPI(title="shop-cs-agent backend", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
errors.install(app)

for r in (auth_api, inquiries, approvals, assistant, customer_api, orders, clock_api, notifications, internal, agent_tools, dev):
    app.include_router(r.router)
