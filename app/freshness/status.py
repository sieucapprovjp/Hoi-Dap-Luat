"""Trạng thái dữ liệu công khai cho M2; M5 sẽ thay bằng logic đầy đủ.

Hiện tại luôn trả "current" (mặc định theo đặc tả M2). Khi M5 hoàn thành,
hàm này sẽ đọc `pending_changes`/`system_state` trong DB:
pending_review nếu có văn bản chờ duyệt, stale nếu quá hạn kiểm tra.
"""

from typing import Literal

DataStatus = Literal["current", "pending_review", "stale"]


def get_data_status() -> DataStatus:
    return "current"
