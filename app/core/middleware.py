import hashlib
import os
import time
from datetime import datetime, timezone
from collections import defaultdict
from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.core.config import settings

# Muối băm quay vòng bí mật theo phiên tiến trình (hoặc ngày)
_PROCESS_SALT = os.urandom(16).hex()


def _get_daily_salt() -> str:
    """Tạo salt thay đổi theo ngày UTC kết hợp bí mật tiến trình để không lưu IP thô."""
    day_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return hashlib.sha256(f"{day_str}:{_PROCESS_SALT}".encode()).hexdigest()[:16]


def anonymize_client_ip(client_ip: str | None) -> str:
    """Băm IP khách bằng muối quay vòng hàng ngày - Không bao giờ lưu IP thô."""
    if not client_ip:
        return "anonymous"
    salt = _get_daily_salt()
    return hashlib.sha256(f"{salt}:{client_ip}".encode()).hexdigest()[:16]


class RateLimiter:
    """Quản lý giới hạn tần suất gọi (in-memory rate limiter)."""

    def __init__(self, limit_per_minute: int):
        self.limit_per_minute = limit_per_minute
        # client_hash -> list of timestamps
        self.requests: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, client_id: str) -> tuple[bool, int]:
        now = time.time()
        window_start = now - 60.0

        # Làm sạch các timestamp cũ
        timestamps = [ts for ts in self.requests[client_id] if ts > window_start]
        self.requests[client_id] = timestamps

        if len(timestamps) >= self.limit_per_minute:
            retry_after = int(60.0 - (now - timestamps[0])) if timestamps else 60
            return False, max(retry_after, 1)

        self.requests[client_id].append(now)
        return True, 0


class SpendGuard:
    """Bảo vệ chi phí API LLM hàng ngày."""

    def __init__(self, max_usd_per_day: float):
        self.max_usd_per_day = max_usd_per_day
        self.current_day: str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.spent_usd: float = 0.0

    def record_spend(self, amount_usd: float) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.current_day:
            self.current_day = today
            self.spent_usd = 0.0
        self.spent_usd += amount_usd

    def is_exceeded(self) -> bool:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.current_day:
            self.current_day = today
            self.spent_usd = 0.0
        return self.spent_usd >= self.max_usd_per_day


rate_limiter = RateLimiter(limit_per_minute=settings.RATE_LIMIT_PER_MIN)
spend_guard = SpendGuard(max_usd_per_day=settings.SPEND_GUARD_USD_PER_DAY)


class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        # 1. Bỏ qua kiểm tra rate-limit cho health check
        path = request.url.path
        if path == "/v1/health":
            response = await call_next(request)
            self._add_security_headers(response, path)
            return response

        # 2. Kiểm tra Spend Guard
        if spend_guard.is_exceeded():
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "error",
                    "code": "SPEND_GUARD_EXCEEDED",
                    "message": "Hệ thống tạm dừng tiếp nhận yêu cầu do đã chạm ngưỡng chi phí bảo vệ trong ngày.",
                },
            )

        # 3. Phân biệt client bằng API key hoặc băm IP với muối quay vòng
        api_key = request.headers.get("X-API-Key")
        if api_key:
            client_identifier = f"key:{hashlib.sha256(api_key.encode()).hexdigest()[:16]}"
        else:
            raw_ip = request.client.host if request.client else "unknown"
            client_identifier = f"guest:{anonymize_client_ip(raw_ip)}"

        allowed, retry_after = rate_limiter.is_allowed(client_identifier)
        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "status": "error",
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Quá số lượt yêu cầu cho phép trong 1 phút. Vui lòng thử lại sau.",
                },
                headers={"Retry-After": str(retry_after)},
            )

        response = await call_next(request)
        self._add_security_headers(response, path)
        return response

    def _add_security_headers(self, response: Response, path: str = "") -> None:
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Route nhúng /embed kiểm soát việc nhúng bằng CSP frame-ancestors (M6);
        # X-Frame-Options SAMEORIGIN đặt ở đây sẽ chặn đối tác nhúng hợp lệ.
        if path != "/embed":
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
