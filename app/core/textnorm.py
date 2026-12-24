"""Chuẩn hoá văn bản cho cột `content_norm` (M1).

`content_norm` phục vụ tìm từ khoá không dấu: Unicode NFC, hạ chữ thường,
bỏ dấu tiếng Việt (gồm cả chữ đ/Đ vốn không tách bằng NFD).
"""

import unicodedata


def normalize_no_diacritics(text: str) -> str:
    nfc = unicodedata.normalize("NFC", text)
    # đ/Đ không có phân rã tổ hợp nên phải thay thủ công trước khi bỏ dấu.
    replaced = nfc.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    without_marks = "".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    )
    return unicodedata.normalize("NFC", without_marks).lower()
