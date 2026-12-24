"""Test M2 theo nghiệm thu trong AGENTS.md.

Lưu ý: biên 3 tỷ và 50 tỷ đồng hiện là GIẢ ĐỊNH (verified=false trong
rules/rules.json); các test biên dưới đây khoá hành vi phân nhóm theo cấu
hình đó, không khẳng định biên là đúng pháp lý.
"""

import random

import pytest
from httpx import AsyncClient

from app.rules.engine import (
    DISCLAIMER,
    assess,
    cached_rules,
    estimate_annual_revenue_million_vnd,
    find_group,
    load_rules,
    select_rule_set,
    validate_groups,
)

VALID_PAYLOAD = {"revenue_million_vnd": 800, "tax_year": 2026}


@pytest.fixture
def rule_set():
    return select_rule_set(cached_rules(), 2026)


@pytest.mark.parametrize(
    "revenue,expected_group",
    [
        (0, "g1"),
        (1_000, "g1"),      # đúng 1 tỷ vẫn thuộc g1
        (1_001, "g2"),
        (3_000, "g2"),      # biên giả định 3 tỷ
        (3_001, "g3"),
        (49_999, "g3"),
        (50_000, "g4"),     # biên giả định 50 tỷ
    ],
)
def test_revenue_group_boundaries(rule_set, revenue, expected_group):
    assert find_group(rule_set, revenue).id == expected_group


def test_groups_cover_0_to_10_pow_7_without_gap_or_overlap(rule_set):
    # Kiểm tra thuộc tính: mọi doanh thu trong dải đều khớp đúng một nhóm.
    samples = {0, 1, 999, 1_000, 1_001, 2_999, 3_000, 3_001, 49_999, 50_000, 50_001, 10**7}
    rng = random.Random(2026)
    samples.update(rng.randrange(0, 10**7 + 1) for _ in range(2_000))
    for revenue in samples:
        matches = [g.id for g in rule_set.groups if g.contains(revenue)]
        assert len(matches) == 1, f"revenue={revenue} khớp {matches}"
    validate_groups(rule_set.groups)  # không raise


def test_boundary_assumptions_flagged_unverified(rule_set):
    by_id = {g.id: g for g in rule_set.groups}
    # Biên 3 tỷ (g2) và 50 tỷ (g3/g4) là giả định theo đặc tả M2.
    assert by_id["g2"].verified is False
    assert by_id["g3"].verified is False
    assert by_id["g4"].verified is False
    assert any("GIẢ ĐỊNH" in note for note in rule_set.assumptions)


def test_unverified_lists_every_unverified_item():
    outcome = assess(revenue_million_vnd=800, tax_year=2026)
    returned = outcome.must_do + outcome.exempt + outcome.notes
    # unverified giữ thứ tự checklist gốc; so theo tập để không phụ thuộc thứ tự nhóm.
    assert set(outcome.unverified) == {i.id for i in returned if not i.verified}
    assert len(outcome.unverified) == len(set(outcome.unverified))
    assert outcome.unverified  # cấu hình hiện tại: mọi mục đều chưa đối chiếu


@pytest.mark.asyncio
async def test_assess_endpoint_shape(client: AsyncClient):
    response = await client.post("/v1/assess", json=VALID_PAYLOAD)
    assert response.status_code == 200
    data = response.json()
    assert data["data_status"] == "current"
    assert data["updated_at"]
    assert data["tax_year"] == 2026
    assert data["revenue_million_vnd"] == 800
    assert data["group"] == {"id": "g1", "label": "Doanh thu đến 1 tỷ đồng"}
    assert data["must_do"] and data["exempt"] and data["notes"]
    assert "common-declare" in data["unverified"]
    assert data["disclaimer"] == DISCLAIMER
    # Tỷ lệ theo ngành chưa có dữ liệu kiểm chứng: bắt buộc null ở M2.
    assert data["rate_by_industry"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "revenue,should_include_change",
    [(800, True), (300, False), (1_500, False)],
)
async def test_changes_affecting_you(client: AsyncClient, revenue, should_include_change):
    response = await client.post(
        "/v1/assess", json={"revenue_million_vnd": revenue, "tax_year": 2026}
    )
    assert response.status_code == 200
    change_ids = [c["id"] for c in response.json()["changes_affecting_you"]]
    assert ("threshold-500-to-1000" in change_ids) is should_include_change


@pytest.mark.asyncio
async def test_tax_year_before_2026_rejected(client: AsyncClient):
    response = await client.post(
        "/v1/assess", json={"revenue_million_vnd": 800, "tax_year": 2025}
    )
    assert response.status_code == 422
    assert "ngoài phạm vi" in response.text


@pytest.mark.asyncio
async def test_negative_revenue_rejected(client: AsyncClient):
    response = await client.post(
        "/v1/assess", json={"revenue_million_vnd": -1, "tax_year": 2026}
    )
    assert response.status_code == 422


def test_estimate_annual_revenue():
    assert estimate_annual_revenue_million_vnd(2.5, 300) == 750.0
    with pytest.raises(ValueError):
        estimate_annual_revenue_million_vnd(2.5, 0)
    with pytest.raises(ValueError):
        estimate_annual_revenue_million_vnd(2.5, 367)
    with pytest.raises(ValueError):
        estimate_annual_revenue_million_vnd(-1, 300)


@pytest.mark.asyncio
async def test_estimate_endpoint(client: AsyncClient):
    response = await client.get(
        "/v1/assess/estimate",
        params={"avg_daily_revenue_million_vnd": 2.5, "days_open_per_year": 300},
    )
    assert response.status_code == 200
    assert response.json()["estimated_annual_revenue_million_vnd"] == 750.0
    bad = await client.get(
        "/v1/assess/estimate",
        params={"avg_daily_revenue_million_vnd": 2.5, "days_open_per_year": 0},
    )
    assert bad.status_code == 422


def test_load_rules_rejects_gap(tmp_path):
    import json

    data = json.loads(load_rules().model_dump_json())
    # Tạo hở ở biên 900-1000: g1 kết thúc ở 900 trong khi g2 bắt đầu sau 1000.
    data["rule_sets"][0]["groups"][0]["max_million_vnd"] = 900
    broken = tmp_path / "rules.json"
    broken.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="chồng lấn hoặc bỏ hở"):
        load_rules(broken)
