"""Router phân loại phạm vi bằng từ khoá trước khi gọi LLM (M4 mục 1)."""

from dataclasses import dataclass

from app.core.textnorm import normalize_no_diacritics

# Nhóm từ khoá -> topic thô dùng cho thống kê ẩn danh (không lưu câu hỏi).
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "hoa_don": ["hoa don"],
    "ke_khai": ["khai thue", "ke khai", "quyet toan"],
    "doanh_thu_nguong": ["doanh thu", "nguong"],
    "ho_kinh_doanh": ["ho kinh doanh"],
    "thue": ["thue", "gtgt", "tncn", "thue thu nhap"],
    "uu_dai_mien_giam": ["giam tru", "mien thue", "duoc mien", "uu dai"],
}

LOCAL_REGULATION_PHRASES = [
    "dia phuong",
    "cua tinh",
    "quy dinh tinh",
    "thong tu tinh",
    "uy ban nhan dan tinh",
]

LOCAL_SUGGESTION = (
    "Câu hỏi thuộc quy định địa phương. Hãy hỏi cơ quan thuế địa phương "
    "hoặc xem cổng thông tin của cơ quan thuế nơi hộ kinh doanh đăng ký."
)
GENERIC_SUGGESTION = (
    "Câu hỏi ngoài phạm vi giải thích chính sách thuế hộ kinh doanh theo văn bản trung ương. "
    "Hãy hỏi cơ quan thuế quản lý trực tiếp hoặc kế toán."
)


@dataclass(frozen=True)
class ScopeDecision:
    in_scope: bool
    topic: str | None
    reason: str | None  # "local_regulation" | "out_of_scope" | None
    suggestion: str | None


def classify_scope(question: str) -> ScopeDecision:
    normalized = normalize_no_diacritics(question)
    if any(phrase in normalized for phrase in LOCAL_REGULATION_PHRASES):
        return ScopeDecision(False, None, "local_regulation", LOCAL_SUGGESTION)
    for topic, keywords in TOPIC_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            return ScopeDecision(True, topic, None, None)
    return ScopeDecision(False, None, "out_of_scope", GENERIC_SUGGESTION)
