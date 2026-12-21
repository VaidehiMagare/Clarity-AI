"""Reusable FastAPI rate-limit dependencies."""

from fastapi import (
    Depends,
    HTTPException,
    Request,
    status,
)

from app.api.dependencies import get_current_user
from app.core.config import RateLimitSettings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.models import User


settings = RateLimitSettings()


# One shared limiter for this application process.
rate_limiter = SlidingWindowRateLimiter(
    window_seconds=settings.rate_limit_window_seconds,
    max_keys=settings.rate_limit_max_keys,
)


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the application's shared rate limiter."""

    return rate_limiter


def enforce_limit(
    limiter: SlidingWindowRateLimiter,
    key: str,
    limit: int,
) -> None:
    """Reject requests that exceed the configured quota."""

    result = limiter.check(
        key=key,
        limit=limit,
    )

    if not result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Too many requests. "
                "Please try again later."
            ),
            headers={
                "Retry-After": str(result.retry_after),
                "Cache-Control": "no-store",
            },
        )


def get_client_ip(request: Request) -> str:
    """Read the client address supplied by the ASGI server."""

    if request.client is None:
        return "unknown"

    return request.client.host


async def limit_registration(
    request: Request,
    limiter: SlidingWindowRateLimiter = Depends(
        get_rate_limiter
    ),
) -> None:
    """Limit registration requests per client IP."""

    enforce_limit(
        limiter=limiter,
        key=f"register:{get_client_ip(request)}",
        limit=settings.rate_limit_register,
    )


async def limit_login(
    request: Request,
    limiter: SlidingWindowRateLimiter = Depends(
        get_rate_limiter
    ),
) -> None:
    """Limit login attempts per client IP."""

    enforce_limit(
        limiter=limiter,
        key=f"login:{get_client_ip(request)}",
        limit=settings.rate_limit_login,
    )


async def limit_upload(
    current_user: User = Depends(get_current_user),
    limiter: SlidingWindowRateLimiter = Depends(
        get_rate_limiter
    ),
) -> None:
    """Limit PDF uploads per authenticated user."""

    enforce_limit(
        limiter=limiter,
        key=f"upload:{current_user.id}",
        limit=settings.rate_limit_upload,
    )


async def limit_search(
    current_user: User = Depends(get_current_user),
    limiter: SlidingWindowRateLimiter = Depends(
        get_rate_limiter
    ),
) -> None:
    """Limit semantic searches per authenticated user."""

    enforce_limit(
        limiter=limiter,
        key=f"search:{current_user.id}",
        limit=settings.rate_limit_search,
    )


async def limit_chat(
    current_user: User = Depends(get_current_user),
    limiter: SlidingWindowRateLimiter = Depends(
        get_rate_limiter
    ),
) -> None:
    """Share a quota between regular and streaming chat."""

    enforce_limit(
        limiter=limiter,
        key=f"chat:{current_user.id}",
        limit=settings.rate_limit_chat,
    )