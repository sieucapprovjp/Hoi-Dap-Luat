"""Làm sạch text trích từ PDF trước khi tách cấu trúc (M3).

- Bỏ dòng đầu/cuối trang lặp lại trên đa số trang (header/footer, số trang).
- Nối dòng bị ngắt giữa câu; giữ nguyên dòng bắt đầu cấu trúc mới
  (Chương/Mục/Điều/Khoản/Điểm) để bộ tách cấu trúc nhận diện.
"""

import re
import unicodedata
from collections import Counter

from app.ingest.extract import PageText
from app.ingest.split import STRUCTURE_LINE_RE

_PAGE_NUMBER_RE = re.compile(r"^\d+$")


def _edge_lines(pages: list[PageText]) -> Counter:
    counter: Counter = Counter()
    for page in pages:
        lines = [ln.strip() for ln in page.text.splitlines() if ln.strip()]
        if lines:
            counter[lines[0]] += 1
            if len(lines) > 1:
                counter[lines[-1]] += 1
    return counter


def _edge_key(line: str) -> str:
    """Khoá so sánh dòng biên trang: gom các biến thể chỉ khác số (Trang 1/2/3...)."""
    return re.sub(r"\d+", "#", line.strip().lower())


def remove_repeated_edges(pages: list[PageText]) -> list[str]:
    """Trả về các dòng còn lại sau khi bỏ header/footer lặp và nối trang."""
    if len(pages) <= 1:
        repeated_keys: set[str] = set()
    else:
        threshold = len(pages) / 2
        key_counts: Counter = Counter()
        for line, count in _edge_lines(pages).items():
            if not STRUCTURE_LINE_RE.match(line):
                key_counts[_edge_key(line)] += count
        repeated_keys = {key for key, count in key_counts.items() if count > threshold}
    lines: list[str] = []
    for page in pages:
        page_lines = [ln.rstrip() for ln in page.text.splitlines()]
        for index, line in enumerate(page_lines):
            stripped = line.strip()
            is_edge = index == 0 or index == len(page_lines) - 1
            if is_edge and not STRUCTURE_LINE_RE.match(stripped):
                if _edge_key(stripped) in repeated_keys:
                    continue
                if _PAGE_NUMBER_RE.match(stripped):
                    continue
            lines.append(line)
    return lines


def join_wrapped_lines(lines: list[str]) -> str:
    output: list[str] = []
    buffer = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            if buffer:
                output.append(buffer)
                buffer = ""
            output.append("")
            continue
        is_structure = bool(STRUCTURE_LINE_RE.match(line))
        if not buffer:
            buffer = line
            continue
        if is_structure:
            output.append(buffer)
            buffer = line
            continue
        if buffer.endswith("-"):
            buffer = buffer[:-1] + line
        elif buffer.endswith((".", ":", ";", "?", "!")):
            output.append(buffer)
            buffer = line
        else:
            buffer = f"{buffer} {line}"
    if buffer:
        output.append(buffer)
    text = unicodedata.normalize("NFC", "\n".join(output))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def clean_pages(pages: list[PageText]) -> str:
    return join_wrapped_lines(remove_repeated_edges(pages))
