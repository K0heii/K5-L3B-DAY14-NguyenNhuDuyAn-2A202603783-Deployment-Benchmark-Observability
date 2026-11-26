"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

App vẫn khởi động được bình thường khi Redis chưa sẵn sàng (không ping lúc import).
"""
import redis

from app.config import settings

r = redis.from_url(
    settings.redis_url,
    decode_responses=True,
    socket_connect_timeout=1.5,
    socket_timeout=1.5,
)


def redis_healthy() -> bool:
    """Ping Redis cho endpoint GET /ready; lỗi kết nối trả về False."""
    try:
        return bool(r.ping())
    except Exception:
        return False


def close_redis() -> None:
    """Đóng connection pool khi shutdown."""
    try:
        r.close()
    except Exception:
        pass
