"""
Rate limiting dùng Redis Sorted Set (tiêu chí 7).

Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây (sliding window).
State lưu trong Redis nên dùng chung giữa nhiều worker/instance và còn sau restart.
"""
import hashlib
import time
import uuid

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    """Kiểm tra sliding window 60s trong Redis; vượt giới hạn trả HTTP 429."""
    limit = settings.rate_limit_per_minute
    now = time.time()
    window_start = now - WINDOW_SECONDS
    key_digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    redis_key = f"ratelimit:{key_digest}"

    try:
        pipe = r.pipeline()
        pipe.zremrangebyscore(redis_key, 0, window_start)
        pipe.zcard(redis_key)
        _, current_count = pipe.execute()

        if current_count >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit} requests per {WINDOW_SECONDS}s)",
                headers={"Retry-After": str(WINDOW_SECONDS)},
            )

        member = f"{now}:{uuid.uuid4().hex}"
        pipe = r.pipeline()
        pipe.zadd(redis_key, {member: now})
        pipe.expire(redis_key, WINDOW_SECONDS * 2)
        pipe.execute()
    except HTTPException:
        raise
    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Rate limiter storage unavailable",
        )
