"""Fixed-window quotas. Production requires its shared Redis counter."""
from collections import OrderedDict
from threading import Lock
from time import monotonic

import redis
from fastapi import HTTPException, Request
from configs.settings import get_settings

settings = get_settings()
_client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
_local = OrderedDict()
_lock = Lock()


def _development_count(key, window):
    now = monotonic()
    with _lock:
        while _local and next(iter(_local.values()))[0] <= now:
            _local.popitem(last=False)
        end, count = _local.get(key, (now + window, 0))
        if key not in _local and len(_local) >= 10000:
            raise HTTPException(503, "Request limiter is at capacity.")
        _local[key] = (end, count + 1)
        return count + 1


def _check(request, operation, limit):
    peer = request.client.host if request.client else "unknown"
    key = f"insa:quota:{operation}:{peer}"
    try:
        with _client.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, nx=True, ex=60)
            pipe.incr(key)
            _, count = pipe.execute()
    except redis.RedisError as exc:
        if settings.ENV == "production":
            raise HTTPException(503, "Request limiter unavailable.") from exc
        count = _development_count(key, 60)
    if count > limit:
        raise HTTPException(429, "Request limit reached. Please retry later.", headers={"Retry-After": "60"})


def check_rate_limit(request: Request):
    _check(request, "general", settings.RATE_LIMIT_GLOBAL)


def check_biometric_rate_limit(request: Request):
    _check(request, "biometric", settings.RATE_LIMIT_BIOMETRIC)


def check_verify_rate_limit(request: Request):
    _check(request, "verify", settings.RATE_LIMIT_VERIFY)
