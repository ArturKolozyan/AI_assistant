from fastapi import FastAPI

from app.api.routes import health
from app.api.routes.webhook import handle_webhook
from app.bootstrap.deps import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Укоренись в Новороссийске",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.include_router(health.router)
    path = settings.webhook_path
    if not path.startswith("/"):
        path = f"/{path}"
    application.add_api_route(path, handle_webhook, methods=["POST"])
    return application


app = create_app()
