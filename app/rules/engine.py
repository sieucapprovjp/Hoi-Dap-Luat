"""Rule Engine thuế hộ kinh doanh (M2).

Nguyên tắc (AGENTS.md): nghĩa vụ được xác định bằng dữ liệu trong
`rules/rules.json` + `rules/changelog.json`, không hardcode ngưỡng trong mã
và LLM không tham gia vào tầng này.
"""

import json
import math
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = REPO_ROOT / "rules" / "rules.json"
CHANGELOG_PATH = REPO_ROOT / "rules" / "changelog.json"

DISCLAIMER = "Thông tin tham khảo, không thay thế tư vấn của cơ quan thuế hoặc kế toán."
FIRST_SUPPORTED_TAX_YEAR = 2026


class OutOfScopeTaxYearError(ValueError):
    """Kỳ thuế ngoài phạm vi hỗ trợ (trước 2026): API trả 422, không tính theo chế độ cũ."""

    def __init__(self, tax_year: int):
        super().__init__(
            f"Kỳ thuế {tax_year} ngoài phạm vi. Hệ thống chỉ hỗ trợ từ kỳ thuế {FIRST_SUPPORTED_TAX_YEAR}."
        )
        self.tax_year = tax_year


class RevenueGroup(BaseModel):
    id: str
    label: str
    min_million_vnd: int
    min_inclusive: bool = True
    max_million_vnd: int | None = None
    max_inclusive: bool = False
    verified: bool = False
    notes: str = ""

    def contains(self, revenue_million_vnd: int) -> bool:
        above_min = (
            revenue_million_vnd >= self.min_million_vnd
            if self.min_inclusive
            else revenue_million_vnd > self.min_million_vnd
        )
        if not above_min:
            return False
        if self.max_million_vnd is None:
            return True
        return (
            revenue_million_vnd <= self.max_million_vnd
            if self.max_inclusive
            else revenue_million_vnd < self.max_million_vnd
        )


class ChecklistItem(BaseModel):
    id: str
    kind: Literal["must_do", "exempt", "note"]
    title: str
    detail: str
    deadline: str | None = None
    legal_basis: str = ""
    verified: bool = False
    effective_from: date
    # Nhóm doanh thu áp dụng; danh sách rỗng nghĩa là áp dụng cho mọi nhóm.
    applies_to_groups: list[str] = Field(default_factory=list)

    def applies_to(self, group_id: str) -> bool:
        return not self.applies_to_groups or group_id in self.applies_to_groups


class RuleSet(BaseModel):
    id: str
    effective_from: date
    tax_year_from: int
    tax_year_to: int | None = None
    verified: bool = False
    assumptions: list[str] = Field(default_factory=list)
    groups: list[RevenueGroup]
    checklist: list[ChecklistItem]

    def covers_year(self, tax_year: int) -> bool:
        return self.tax_year_from <= tax_year and (
            self.tax_year_to is None or tax_year <= self.tax_year_to
        )


class RulesFile(BaseModel):
    rule_sets: list[RuleSet]


class RevenueCondition(BaseModel):
    """Điều kiện doanh thu của một thay đổi, nằm trong dữ liệu (không hardcode)."""

    min_million_vnd_exclusive: int | None = None
    min_million_vnd_inclusive: int | None = None
    max_million_vnd_inclusive: int | None = None
    max_million_vnd_exclusive: int | None = None

    def matches(self, revenue_million_vnd: int) -> bool:
        if self.min_million_vnd_exclusive is not None and not (
            revenue_million_vnd > self.min_million_vnd_exclusive
        ):
            return False
        if self.min_million_vnd_inclusive is not None and not (
            revenue_million_vnd >= self.min_million_vnd_inclusive
        ):
            return False
        if self.max_million_vnd_inclusive is not None and not (
            revenue_million_vnd <= self.max_million_vnd_inclusive
        ):
            return False
        if self.max_million_vnd_exclusive is not None and not (
            revenue_million_vnd < self.max_million_vnd_exclusive
        ):
            return False
        return True


class ChangelogEntry(BaseModel):
    id: str
    effective_from: date
    summary_vi: str
    verified: bool = False
    doc_ref: str | None = None
    todo: str | None = None
    condition: RevenueCondition


@dataclass(frozen=True)
class AssessOutcome:
    rule_set_id: str
    group: RevenueGroup
    must_do: list[ChecklistItem]
    exempt: list[ChecklistItem]
    notes: list[ChecklistItem]
    changes_affecting_you: list[ChangelogEntry]
    # Id của các mục chưa đối chiếu với văn bản gốc (verified=false),
    # để tầng hiển thị luôn gắn nhãn "chưa đối chiếu".
    unverified: list[str]


def validate_groups(groups: list[RevenueGroup]) -> None:
    """Nhóm doanh thu phải phủ kín từ 0, không chồng lấn và không bỏ hở."""
    if not groups:
        raise ValueError("Bộ quy tắc không có nhóm doanh thu nào")
    ordered = sorted(groups, key=lambda g: g.min_million_vnd)
    first = ordered[0]
    if first.min_million_vnd != 0 or not first.min_inclusive:
        raise ValueError("Nhóm đầu tiên phải bắt đầu từ 0 (bao gồm cận dưới)")
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        if prev.max_million_vnd is None:
            raise ValueError(f"Nhóm {prev.id} không được là nhóm mở ở giữa dãy")
        contiguous = cur.min_million_vnd == prev.max_million_vnd
        exactly_one_inclusive = prev.max_inclusive != cur.min_inclusive
        if not (contiguous and exactly_one_inclusive):
            raise ValueError(
                f"Nhóm {cur.id} chồng lấn hoặc bỏ hở so với nhóm {prev.id} "
                f"tại biên {prev.max_million_vnd} triệu đồng"
            )
    if ordered[-1].max_million_vnd is not None:
        raise ValueError("Nhóm cuối cùng phải mở ở cận trên (không có doanh thu tối đa)")


def load_rules(path: Path = RULES_PATH) -> RulesFile:
    data = json.loads(path.read_text(encoding="utf-8"))
    rules = RulesFile.model_validate(data)
    for rule_set in rules.rule_sets:
        validate_groups(rule_set.groups)
    return rules


def load_changelog(path: Path = CHANGELOG_PATH) -> list[ChangelogEntry]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [ChangelogEntry.model_validate(entry) for entry in data]


@lru_cache(maxsize=1)
def cached_rules() -> RulesFile:
    return load_rules()


@lru_cache(maxsize=1)
def cached_changelog() -> tuple[ChangelogEntry, ...]:
    return tuple(load_changelog())


def select_rule_set(rules: RulesFile, tax_year: int) -> RuleSet:
    if tax_year < FIRST_SUPPORTED_TAX_YEAR:
        raise OutOfScopeTaxYearError(tax_year)
    for rule_set in rules.rule_sets:
        if rule_set.covers_year(tax_year):
            return rule_set
    raise OutOfScopeTaxYearError(tax_year)


def find_group(rule_set: RuleSet, revenue_million_vnd: int) -> RevenueGroup:
    if revenue_million_vnd < 0:
        raise ValueError("Doanh thu không được âm")
    matches = [g for g in rule_set.groups if g.contains(revenue_million_vnd)]
    if len(matches) != 1:
        raise ValueError(
            f"Doanh thu {revenue_million_vnd} triệu khớp {len(matches)} nhóm; cấu hình quy tắc không nhất quán"
        )
    return matches[0]


def changes_for_revenue(
    changelog: list[ChangelogEntry] | tuple[ChangelogEntry, ...],
    revenue_million_vnd: int,
) -> list[ChangelogEntry]:
    return [e for e in changelog if e.condition.matches(revenue_million_vnd)]


def assess(
    *,
    revenue_million_vnd: int,
    tax_year: int,
    rules: RulesFile | None = None,
    changelog: list[ChangelogEntry] | tuple[ChangelogEntry, ...] | None = None,
) -> AssessOutcome:
    if revenue_million_vnd < 0:
        raise ValueError("Doanh thu không được âm")
    rules = rules or cached_rules()
    changelog = cached_changelog() if changelog is None else changelog
    rule_set = select_rule_set(rules, tax_year)
    group = find_group(rule_set, revenue_million_vnd)
    applicable = [item for item in rule_set.checklist if item.applies_to(group.id)]
    return AssessOutcome(
        rule_set_id=rule_set.id,
        group=group,
        must_do=[i for i in applicable if i.kind == "must_do"],
        exempt=[i for i in applicable if i.kind == "exempt"],
        notes=[i for i in applicable if i.kind == "note"],
        changes_affecting_you=changes_for_revenue(changelog, revenue_million_vnd),
        unverified=[i.id for i in applicable if not i.verified],
    )


def estimate_annual_revenue_million_vnd(
    avg_daily_revenue_million_vnd: float, days_open_per_year: int
) -> float:
    """Ước tính doanh thu năm = doanh thu trung bình ngày x số ngày bán trong năm."""
    if not math.isfinite(avg_daily_revenue_million_vnd) or avg_daily_revenue_million_vnd < 0:
        raise ValueError("Doanh thu trung bình ngày phải là số không âm")
    if not (1 <= days_open_per_year <= 366):
        raise ValueError("Số ngày bán trong năm phải từ 1 đến 366")
    return avg_daily_revenue_million_vnd * days_open_per_year
