import os

from slowapi import Limiter
from slowapi.util import get_remote_address


def _rate_limit_key(request):  # type: ignore[no-untyped-def]
    forwarded = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return get_remote_address(request)


limiter = Limiter(
    key_func=_rate_limit_key,
    enabled=os.environ.get("RATE_LIMIT_ENABLED", "true").lower() != "false",
)
