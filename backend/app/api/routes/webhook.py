import hmac

from fastapi import Header, HTTPException, Request, Response

from app.bootstrap.deps import get_settings


async def handle_webhook(
    request: Request,
    x_max_bot_api_secret: str | None = Header(default=None, alias="X-Max-Bot-Api-Secret"),
) -> Response:
    settings = get_settings()
    expected = settings.max_webhook_secret
    if expected:
        provided = x_max_bot_api_secret or ""
        if not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=403, detail="Forbidden")
    await request.body()
    return Response(status_code=200)
