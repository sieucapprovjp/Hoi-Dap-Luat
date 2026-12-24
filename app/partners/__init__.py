"""Đối tác tích hợp (M6): kho partner, khoá API dạng băm, CLI tạo khoá."""

from app.partners.store import (
    PartnerRecord,
    create_partner,
    get_partner_store,
    hash_key,
)

__all__ = ["PartnerRecord", "create_partner", "get_partner_store", "hash_key"]
