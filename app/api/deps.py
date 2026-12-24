"""Xác thực đối tác tuỳ chọn cho API công khai (M6).

Không gửi X-API-Key: khách dùng thử/demo công khai, chịu giới hạn toàn cục
của middleware. Gửi X-API-Key: phải hợp lệ + đang active + Origin (nếu có)
nằm trong danh sách cho phép; vượt hạn mức riêng của đối tác trả 429.

Khoá chỉ đối chiếu bản băm; đối tác không có cách nào thay đổi nội dung
trả lời — dependency này không truyền bất kỳ dữ liệu đối tác nào vào logic.
"""

from fastapi import HTTPException, Request, status

from app.core.middleware import RateLimiter
from app.partners.store import PartnerRecord, get_partner_store, hash_key

_partner_limiters: dict[int, RateLimiter] = {}


def get_optional_partner(request: Request) -> PartnerRecord | None:
    raw_key = request.headers.get("X-API-Key")
    if not raw_key:
        return None
    partner = get_partner_store().get_by_hash(hash_key(raw_key))
    if partner is None or not partner.active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key không hợp lệ hoặc đối tác đã bị ngừng kích hoạt",
        )
    origin = request.headers.get("Origin")
    if origin and partner.allowed_origins and origin not in partner.allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin không nằm trong danh sách cho phép của đối tác",
        )
    limiter = _partner_limiters.get(partner.id)
    if limiter is None or limiter.limit_per_minute != partner.rate_limit_per_min:
        limiter = RateLimiter(partner.rate_limit_per_min)
        _partner_limiters[partner.id] = limiter
    allowed, retry_after = limiter.is_allowed(f"partner:{partner.id}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Vượt hạn mức yêu cầu của đối tác trong 1 phút",
            headers={"Retry-After": str(retry_after)},
        )
    return partner
