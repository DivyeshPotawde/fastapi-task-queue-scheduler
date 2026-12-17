
"""Fixed-window rate limiter for task submission.

The counter increment and its TTL are applied inside a single Lua script so
the whole check is atomic. Doing `INCR` then `EXPIRE` as two round trips
leaves a window where a crash between them produces a key that never expires.
"""

from fastapi import HTTPException

from app.config import RATE_LIMIT_MAX_REQUESTS, RATE_LIMIT_WINDOW_SECONDS
from app.redis_client import redis_client

MAX_REQUESTS = RATE_LIMIT_MAX_REQUESTS
WINDOW_SECONDS = RATE_LIMIT_WINDOW_SECONDS

RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])

if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

local ttl = redis.call('TTL', KEYS[1])

return {count, ttl}
"""


def check_task_rate_limit(client_ip: str):

    key = f"rate_limit:tasks:{client_ip}"

    count, ttl = redis_client.eval(
        RATE_LIMIT_SCRIPT,
        1,
        key,
        WINDOW_SECONDS
    )

    if int(count) > MAX_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Rate limit exceeded. Maximum {MAX_REQUESTS} requests "
                f"per {WINDOW_SECONDS} seconds."
            ),
            headers={"Retry-After": str(max(int(ttl), 1))}
        )
