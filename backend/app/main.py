"""SRE Copilot API entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agents.graph import get_workflow
from .agents.llm import get_llm
from .api.routes import actions, audit, chat, cluster, incidents
from .collectors.registry import get_gateway
from .core.config import settings
from .core.database import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s — %(message)s")
log = logging.getLogger("sre-copilot")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    gateway = get_gateway()
    await gateway.initialise()
    get_workflow()  # compile the agent graph once at startup
    log.info("telemetry sources: %s", gateway.sources())
    log.info("llm provider: %s", get_llm().name)
    log.info("scenario: %s", gateway.simulator.describe()["key"])
    yield


app = FastAPI(
    title=settings.app_name,
    description=("AI SRE Copilot — evidence-first incident investigation, ranked "
                 "root-cause hypotheses and approval-gated remediation for "
                 "Kubernetes."),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (chat.router, cluster.router, incidents.router,
               actions.router, audit.router):
    app.include_router(router, prefix=settings.api_prefix)


@app.get("/health", tags=["meta"])
async def health() -> dict:
    gateway = get_gateway()
    return {"status": "ok", "app": settings.app_name,
            "sources": gateway.sources(), "llm": get_llm().name,
            "scenario": gateway.simulator.describe(),
            "dry_run": settings.dry_run_actions,
            "require_approval": settings.require_approval}
