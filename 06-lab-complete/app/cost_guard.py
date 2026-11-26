"""
Cost guard dùng Redis (tiêu chí 8).

Cộng dồn chi phí LLM theo token vào Redis; vượt DAILY_BUDGET_USD trả HTTP 402.
"""
from datetime import datetime, timezone

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006
BUDGET_TTL_SECONDS = 2 * 24 * 3600  # 2 ngày


def _today_budget_key() -> str:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"cost:daily:{day}"


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    try:
        raw = r.get(_today_budget_key())
        current_cost = float(raw) if raw is not None else 0.0
    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Cost guard storage unavailable",
        )

    if current_cost >= settings.daily_budget_usd:
        raise HTTPException(
            status_code=402,
            detail="Daily LLM budget exceeded",
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí request vào Redis, trả về chi phí request."""
    cost = (
        (input_tokens / 1000.0) * PRICE_INPUT_PER_1K
        + (output_tokens / 1000.0) * PRICE_OUTPUT_PER_1K
    )
    key = _today_budget_key()
    try:
        pipe = r.pipeline()
        pipe.incrbyfloat(key, cost)
        pipe.expire(key, BUDGET_TTL_SECONDS)
        pipe.execute()
    except RedisError:
        pass
    return round(cost, 8)
