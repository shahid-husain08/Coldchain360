"""
Rate Limiting Infrastructure for ColdChain360 (Phase 5A.7 - SEC-02)

Provides:
1. Thread-safe and async-safe in-memory sliding-window rate limiting.
2. Per-user quota isolation with fallback to client IP.
3. HTTP 429 Too Many Requests response with standard RFC 6585 / 7231 'Retry-After' header.
4. Clean reset and inspection hooks for automated test suites.
5. Zero external infrastructure dependencies (No Redis requirement).
"""
import asyncio
import logging
import math
import time
from typing import Dict, List, Optional
from fastapi import Depends, HTTPException, Request, status

from app.core.config import settings
from app.api.deps import get_current_user
from app.models.organization import User

logger = logging.getLogger(__name__)


class InMemorySlidingWindowRateLimiter:
    """
    Sliding window in-memory rate limiter.
    
    Tracks request timestamps within a moving time window (default: 60 seconds).
    Thread-safe and coroutine-safe using asyncio.Lock.
    """

    def __init__(
        self,
        default_limit: int = 10,
        window_seconds: float = 60.0,
    ) -> None:
        self.default_limit = default_limit
        self.window_seconds = window_seconds
        self._buckets: Dict[str, List[float]] = {}
        self._lock = asyncio.Lock()

    async def check_rate_limit(
        self,
        request: Request,
        current_user: Optional[User] = None,
        limit_override: Optional[int] = None,
    ) -> None:
        """
        Evaluate rate limit for the incoming request.
        
        Key precedence:
        1. Authenticated User ID: 'user:{user_id}' (Tenant & Customer isolated)
        2. Client IP: 'ip:{client_host}' (Fallback)
        """
        limit = limit_override if limit_override is not None else settings.EXPORT_RATE_LIMIT_PER_MINUTE
        if limit <= 0:
            return  # Rate limiting disabled

        if current_user and getattr(current_user, "id", None):
            key = f"user:{current_user.id}"
        elif request.client and request.client.host:
            key = f"ip:{request.client.host}"
        else:
            key = "anonymous"

        now = time.time()
        cutoff = now - self.window_seconds

        try:
            async with self._lock:
                timestamps = self._buckets.get(key, [])
                # Evict timestamps outside the sliding window
                valid_timestamps = [t for t in timestamps if t > cutoff]

                if len(valid_timestamps) >= limit:
                    # Calculate retry after based on the oldest timestamp in the active window
                    oldest = valid_timestamps[0]
                    retry_after = max(1, math.ceil(self.window_seconds - (now - oldest)))
                    logger.warning(
                        f"Rate limit exceeded for {key} on {request.url.path}. "
                        f"Limit: {limit}/{int(self.window_seconds)}s, Active: {len(valid_timestamps)}, Retry-After: {retry_after}s"
                    )
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Export rate limit exceeded. Maximum {limit} exports per minute allowed. Please retry in {retry_after} seconds.",
                        headers={"Retry-After": str(retry_after)},
                    )

                valid_timestamps.append(now)
                self._buckets[key] = valid_timestamps

                # Periodically purge empty keys to prevent unbounded memory growth
                if len(self._buckets) > 1000:
                    keys_to_delete = [
                        k for k, v in self._buckets.items()
                        if not any(t > cutoff for t in v)
                    ]
                    for k in keys_to_delete:
                        del self._buckets[k]

        except HTTPException:
            raise
        except Exception as e:
            # Resilient fallback: log exception and fail-open rather than denying legitimate traffic
            logger.error(f"Unexpected error in rate limiter for key {key}: {e}", exc_info=True)

    async def reset(self) -> None:
        """Clear all rate limit buckets (used in test fixtures)."""
        async with self._lock:
            self._buckets.clear()

    async def get_count(self, key: str) -> int:
        """Inspect active request count within current window."""
        now = time.time()
        cutoff = now - self.window_seconds
        async with self._lock:
            timestamps = self._buckets.get(key, [])
            return len([t for t in timestamps if t > cutoff])


# Global rate limiter instance for export endpoints
export_rate_limiter = InMemorySlidingWindowRateLimiter(
    default_limit=settings.EXPORT_RATE_LIMIT_PER_MINUTE,
    window_seconds=60.0,
)


async def check_export_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> None:
    """
    FastAPI dependency enforcing export rate limits.
    Enforces authentication first (HTTP 401 via get_current_user).
    """
    await export_rate_limiter.check_rate_limit(
        request=request,
        current_user=current_user,
    )

