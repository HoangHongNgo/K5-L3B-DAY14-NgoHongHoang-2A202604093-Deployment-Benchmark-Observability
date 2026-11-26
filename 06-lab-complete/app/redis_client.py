"""Kết nối Redis dùng chung. Client tạo lazy (không kết nối lúc import)."""
import redis

from app.config import settings

r = redis.from_url(
    settings.redis_url,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)


def redis_healthy() -> bool:
    try:
        return bool(r.ping())
    except Exception:
        return False
