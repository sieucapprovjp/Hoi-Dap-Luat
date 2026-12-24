"""Tách cấu trúc văn bản: Chương > Mục > Điều > Khoản > Điểm (M3).

Mỗi chunk là một Điều; nếu Điều dài hơn ngưỡng ký tự cấu hình thì tách
thành các chunk theo Khoản. Điểm được đếm và giữ trong nội dung Khoản.
"""

import re
from dataclasses import dataclass, field

# Nhãn đường dẫn chỉ lấy "Chương II"/"Mục 1", không dính dòng tiêu đề phụ phía sau.
CHAPTER_RE = re.compile(r"^(Chương\s+(?:[IVX]+|\d+))\b.*$")
SECTION_RE = re.compile(r"^(Mục\s+(?:\d+|[IVX]+))\b.*$")
ARTICLE_RE = re.compile(r"^Điều\s+(\d+)\.\s*(.*)$")
CLAUSE_RE = re.compile(r"^(\d+)\.\s+(.*)$")
POINT_RE = re.compile(r"^([a-zđ])\)\s+")

STRUCTURE_LINE_RE = re.compile(
    r"^(Chương\s+(?:[IVX]+|\d+)\b|Mục\s+(?:\d+|[IVX]+)\b|Điều\s+\d+\.|(\d+)\.\s|([a-zđ])\)\s)"
)


@dataclass(frozen=True)
class ChunkDraft:
    path_text: str
    article: str | None
    clause: str | None
    point: str | None
    content: str
    level: str  # "article" | "clause"


@dataclass
class ParseResult:
    chunks: list[ChunkDraft] = field(default_factory=list)
    chapters: int = 0
    articles: int = 0
    clauses: int = 0
    points: int = 0


def _join_lines(lines: list[str]) -> str:
    return "\n".join(ln.strip() for ln in lines if ln.strip()).strip()


def _path(parts: list[str]) -> str:
    return " > ".join(p for p in parts if p)


def parse_structure(text: str, *, max_chars: int) -> ParseResult:
    result = ParseResult()
    chapter: str | None = None
    section: str | None = None

    # Gom các đoạn Điều: (số, dòng tiêu đề còn lại, các dòng tiếp theo, prefix đường dẫn)
    articles: list[tuple[str, str, list[str], list[str]]] = []
    current: tuple[str, str, list[str], list[str]] | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if current is not None:
                current[2].append(raw_line)
            continue
        chapter_match = CHAPTER_RE.match(line)
        section_match = SECTION_RE.match(line)
        article_match = ARTICLE_RE.match(line)
        if chapter_match:
            chapter = chapter_match.group(1).strip()
            section = None
            result.chapters += 1
            current = None
            continue
        if section_match:
            section = section_match.group(1).strip()
            current = None
            continue
        if article_match:
            current = (
                article_match.group(1),
                article_match.group(2).strip(),
                [],
                [chapter or "", section or ""],
            )
            articles.append(current)
            result.articles += 1
            continue
        if current is not None:
            current[2].append(raw_line)
        # Dòng ngoài Điều đầu tiên (phần mở đầu) được bỏ qua ở tầng chunk.

    for article_no, title, body_lines, prefix_parts in articles:
        article_path = _path([*prefix_parts, f"Điều {article_no}"])
        # Đếm Khoản/Điểm ở đầu dòng trong thân Điều.
        clause_marks: list[tuple[int, str, str]] = []  # (index trong body_lines, số khoản, phần còn lại)
        for idx, raw in enumerate(body_lines):
            stripped = raw.strip()
            if POINT_RE.match(stripped):
                result.points += 1
            clause_match = CLAUSE_RE.match(stripped)
            if clause_match and not ARTICLE_RE.match(stripped):
                clause_marks.append((idx, clause_match.group(1), clause_match.group(2)))
        result.clauses += len(clause_marks)

        full_body_lines = ([title] if title else []) + body_lines
        full_content = _join_lines([f"Điều {article_no}."] + full_body_lines)

        if len(full_content) <= max_chars or not clause_marks:
            if len(full_content) > max_chars and not clause_marks:
                # Điều dài không có Khoản: cắt theo đoạn ở ngưỡng cấu hình.
                paragraphs = [p.strip() for p in full_content.split("\n") if p.strip()]
                buf: list[str] = []
                buf_len = 0
                for para in paragraphs:
                    if buf and buf_len + len(para) > max_chars:
                        result.chunks.append(
                            ChunkDraft(article_path, article_no, None, None, "\n".join(buf), "article")
                        )
                        buf, buf_len = [para], len(para)
                    else:
                        buf.append(para)
                        buf_len += len(para)
                if buf:
                    result.chunks.append(
                        ChunkDraft(article_path, article_no, None, None, "\n".join(buf), "article")
                    )
            else:
                result.chunks.append(
                    ChunkDraft(article_path, article_no, None, None, full_content, "article")
                )
            continue

        # Điều dài: tách theo Khoản; phần mở đầu trước Khoản 1 gắn vào Khoản 1.
        intro_lines = ([title] if title else []) + body_lines[: clause_marks[0][0]]
        for i, (start_idx, clause_no, _rest) in enumerate(clause_marks):
            end_idx = clause_marks[i + 1][0] if i + 1 < len(clause_marks) else len(body_lines)
            clause_lines = body_lines[start_idx:end_idx]
            content_lines = (intro_lines if i == 0 else []) + clause_lines
            content = _join_lines(content_lines)
            if not content.startswith(f"{clause_no}."):
                content = f"{clause_no}. {content}"
            result.chunks.append(
                ChunkDraft(
                    path_text=_path([article_path, f"Khoản {clause_no}"]),
                    article=article_no,
                    clause=clause_no,
                    point=None,
                    content=content,
                    level="clause",
                )
            )
            intro_lines = []
    return result
