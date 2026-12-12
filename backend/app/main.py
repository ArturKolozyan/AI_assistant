from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import health
from app.api.routes.mcp import handle_mcp
from app.api.routes.webhook import handle_webhook
from app.bootstrap.deps import setup_runtime, teardown_runtime


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    setup_runtime()
    yield
    teardown_runtime()


def create_app() -> FastAPI:
    application = FastAPI(
        title="Укоренись в Новороссийске",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        telemetry={"tracing": False, "metrics": False, "logs": False},
    )
    application.include_router(health.router)
    application.add_api_route("/webhook", handle_webhook, methods=["POST"])
    application.add_api_route("/mcp", handle_mcp, methods=["POST", "GET", "DELETE"])
    return application


app = create_app()
