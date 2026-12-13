import secrets

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from fastapi import Header, HTTPException, Request

from app.config import get_settings


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = get_settings().api_key
    if expected and not (x_api_key and secrets.compare_digest(x_api_key, expected)):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


async def get_queue(request: Request) -> ArqRedis:
    if getattr(request.app.state, "queue", None) is None:
        request.app.state.queue = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return request.app.state.queue
