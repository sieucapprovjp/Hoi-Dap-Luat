"""Trích text từ PDF bằng pypdf (M3). Không tải gì từ internet.

Trang có quá ít ký tự bị báo cáo là nghi scan/ảnh; OCR tiếng Việt chỉ chạy
khi được bật rõ ràng (--ocr) và có sẵn pytesseract + thư viện render PDF.
"""

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from app.core.config import settings


@dataclass(frozen=True)
class PageText:
    page: int  # số trang 1-based
    text: str


def extract_pages_from_pdf(path: Path) -> list[PageText]:
    reader = PdfReader(str(path))
    pages: list[PageText] = []
    for index, page in enumerate(reader.pages, start=1):
        pages.append(PageText(page=index, text=page.extract_text() or ""))
    return pages


def extract_pages_from_text(path: Path) -> list[PageText]:
    """Đọc file .txt như một trang duy nhất (phục vụ test/dev với đoạn trích mẫu)."""
    return [PageText(page=1, text=path.read_text(encoding="utf-8"))]


def extract_pages(path: Path) -> list[PageText]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pages_from_pdf(path)
    if suffix == ".txt":
        return extract_pages_from_text(path)
    raise ValueError(f"Định dạng không hỗ trợ: {path.suffix} (chỉ nhận .pdf hoặc .txt)")


def _is_weird_char(ch: str) -> bool:
    return ch == "�" or (ord(ch) < 32 and ch not in "\n\t\r")


def quality_report(pages: list[PageText]) -> dict:
    low_threshold = settings.INGEST_LOW_TEXT_PAGE_CHARS
    total_chars = sum(len(p.text) for p in pages)
    weird = sum(1 for p in pages for ch in p.text if _is_weird_char(ch))
    return {
        "total_pages": len(pages),
        "low_text_pages": [p.page for p in pages if len(p.text.strip()) < low_threshold],
        "total_chars": total_chars,
        "weird_char_ratio": (weird / total_chars) if total_chars else 0.0,
    }


def try_ocr_low_text_pages(
    pages: list[PageText], pdf_path: Path | None = None
) -> list[PageText]:
    """OCR các trang ít text bằng PyMuPDF render + pytesseract (lang=vie).

    Chỉ thay thế nội dung của trang bị coi là scan/ảnh; trang đã có lớp text
    được giữ nguyên. Ném RuntimeError rõ ràng nếu thiếu công cụ hoặc thiếu
    đường dẫn PDF (không có cách render trang từ PageText thuần). OCR cần
    môi trường cài sẵn ngoài Python: binary tesseract với dữ liệu vie.
    """
    if pdf_path is None:
        raise RuntimeError(
            "OCR cần đường dẫn file PDF để render trang; hãy truyền pdf_path "
            "hoặc nạp bản PDF có lớp text."
        )
    try:
        import fitz
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "OCR chưa khả dụng: cần PyMuPDF + Pillow + pytesseract + tesseract (lang=vie). "
            "Hãy cài ngoài hệ thống hoặc tắt --ocr và nạp bản PDF có text."
        ) from exc

    low_threshold = settings.INGEST_LOW_TEXT_PAGE_CHARS
    low_pages = {p.page for p in pages if len(p.text.strip()) < low_threshold}
    if not low_pages:
        return pages

    document = fitz.open(str(pdf_path))
    try:
        result: list[PageText] = []
        for page in pages:
            if page.page not in low_pages:
                result.append(page)
                continue
            pixmap = document[page.page - 1].get_pixmap(dpi=300)
            image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
            ocr_text = pytesseract.image_to_string(image, lang="vie")
            result.append(PageText(page=page.page, text=ocr_text))
        return result
    finally:
        document.close()
