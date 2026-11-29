from fastapi import FastAPI

from app.api.routes import health
from app.api.routes.webhook import handle_webhook


def create_app() -> FastAPI:
    application = FastAPI(
        title="Укоренись в Новороссийске",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.include_router(health.router)
    application.add_api_route("/webhook", handle_webhook, methods=["POST"])
    return application


app = create_app()
