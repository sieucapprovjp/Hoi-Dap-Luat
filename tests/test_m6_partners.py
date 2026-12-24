"""Test M6: đối tác, khung nhúng, thống kê k-anonymity, không định danh."""

import json
from datetime import date

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.partners.store import FilePartnerStore, create_partner, hash_key
from app.stats.events import EventRecord, FileEventStore, aggregate_events

ASSESS = {"revenue_million_vnd": 800, "tax_year": 2026}


@pytest.fixture
def partner_store(tmp_path):
    return FilePartnerStore(tmp_path / "partners.json")


@pytest.fixture
def partner(partner_store, monkeypatch):
    monkeypatch.setattr("app.api.deps.get_partner_store", lambda: partner_store)
    monkeypatch.setattr("app.api.v1.embed.get_partner_store", lambda: partner_store)
    record, raw_key = create_partner(
        partner_store,
        name="Đối tác kiểm thử ACME",
        allowed_origins=["https://partner.example.com"],
        color="#0055aa",
        logo_url="https://partner.example.com/logo.png",
        rate_limit_per_min=60,
    )
    return record, raw_key


@pytest.mark.asyncio
async def test_wrong_api_key_rejected(client: AsyncClient, partner):
    response = await client.post(
        "/v1/assess", json=ASSESS, headers={"X-API-Key": "rl_khoa-sai-hoan-toan"}
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_valid_key_and_allowed_origin(client: AsyncClient, partner):
    record, raw_key = partner
    response = await client.post(
        "/v1/assess",
        json=ASSESS,
        headers={"X-API-Key": raw_key, "Origin": "https://partner.example.com"},
    )
    assert response.status_code == 200
    # Đối tác không chèn được nội dung tùy ý vào câu trả lời.
    assert record.name not in response.text


@pytest.mark.asyncio
async def test_disallowed_origin_rejected(client: AsyncClient, partner):
    record, raw_key = partner
    response = await client.post(
        "/v1/assess",
        json=ASSESS,
        headers={"X-API-Key": raw_key, "Origin": "https://evil.example.com"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_partner_without_key_still_public(client: AsyncClient, partner):
    response = await client.post("/v1/assess", json=ASSESS)
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_partner_rate_limit_429(client: AsyncClient, partner_store, monkeypatch):
    monkeypatch.setattr("app.api.deps.get_partner_store", lambda: partner_store)
    record, raw_key = create_partner(
        partner_store, name="Rate", allowed_origins=[], rate_limit_per_min=2
    )
    headers = {"X-API-Key": raw_key}
    assert (await client.post("/v1/assess", json=ASSESS, headers=headers)).status_code == 200
    assert (await client.post("/v1/assess", json=ASSESS, headers=headers)).status_code == 200
    third = await client.post("/v1/assess", json=ASSESS, headers=headers)
    assert third.status_code == 429


@pytest.mark.asyncio
async def test_embed_applies_only_logo_and_color(client: AsyncClient, partner):
    record, _raw = partner
    response = await client.get(
        f"/embed?partner={record.id}&text=INJECTED-CONTENT&name=hacked"
    )
    assert response.status_code == 200
    html = response.text
    assert "--partner-color:#0055aa" in html
    assert "partner.example.com/logo.png" in html
    assert "INJECTED-CONTENT" not in html
    assert "hacked" not in html
    csp = response.headers.get("content-security-policy", "")
    assert "frame-ancestors" in csp
    assert "https://partner.example.com" in csp
    # Không bị X-Frame-Options SAMEORIGIN toàn cục chặn nhúng.
    assert response.headers.get("x-frame-options") != "SAMEORIGIN"


@pytest.mark.asyncio
async def test_embed_unknown_partner_404(client: AsyncClient, partner):
    response = await client.get("/embed?partner=999999")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_embed_sanitizes_malicious_color(client: AsyncClient, partner_store, monkeypatch):
    monkeypatch.setattr("app.api.v1.embed.get_partner_store", lambda: partner_store)
    record, _raw = create_partner(
        partner_store,
        name="Xấu",
        allowed_origins=[],
        color='red;}<script>alert(1)</script>',
        logo_url='javascript:alert(1)',
    )
    response = await client.get(f"/embed?partner={record.id}")
    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    assert "javascript:alert(1)" not in response.text


def test_api_key_stored_only_as_hash(partner_store):
    record, raw_key = create_partner(partner_store, name="Hashcheck")
    assert record.api_key_hash == hash_key(raw_key)
    assert raw_key not in json.dumps(record.to_dict())


def test_stats_suppresses_cells_below_k():
    day = date(2026, 11, 9)
    events = (
        [EventRecord(day=day, topic="hoa_don", partner_id=1, group_id="g1")] * 19
        + [EventRecord(day=day, topic="thue", partner_id=1, group_id="g1")]
        + [EventRecord(day=day, topic="assess", partner_id=1, group_id="g2")] * 20
    )
    result = aggregate_events(events, min_cell=20)
    # Ô 19 và ô 1 bị ẩn hoàn toàn; ô 20 hiện.
    assert result["by_topic"] == {"2026-11-09": {"assess": 20}}
    assert result["by_revenue_group"] == {"2026-11-09": {"g1": 20, "g2": 20}}


def test_file_event_store_writes_no_identifiers(tmp_path):
    path = tmp_path / "events.jsonl"
    store = FileEventStore(path)
    store.append(EventRecord(day=date(2026, 11, 9), topic="assess", partner_id=3, group_id="g1"))
    line = path.read_text(encoding="utf-8").strip()
    record = json.loads(line)
    assert set(record.keys()) == {"day", "partner_id", "topic", "group_id"}
    events = store.list(partner_id=3)
    assert len(events) == 1 and events[0].group_id == "g1"


@pytest.mark.asyncio
async def test_admin_stats_requires_token_and_suppresses(
    client: AsyncClient, monkeypatch
):
    from app.api.v1 import admin as admin_module

    day = date(2026, 11, 9)
    fixture_events = [EventRecord(day=day, topic="hoa_don", partner_id=7)] * 5 + [
        EventRecord(day=day, topic="thue", partner_id=7)
    ] * 25
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "test-admin-token")
    monkeypatch.setattr(admin_module, "list_events_for_stats", lambda **kw: fixture_events)

    denied = await client.get("/admin/stats")
    assert denied.status_code == 401

    ok = await client.get(
        "/admin/stats?partner=7&from=2026-11-01&to=2026-11-30",
        headers={"X-Admin-Token": "test-admin-token"},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["partner_id"] == 7
    assert data["from"] == "2026-11-01"
    assert data["by_topic"] == {"2026-11-09": {"thue": 25}}
    assert "hoa_don" not in json.dumps(data)


@pytest.mark.asyncio
async def test_assess_records_group_event(client: AsyncClient, monkeypatch):
    from app.api.v1 import assess as assess_module

    captured = []
    monkeypatch.setattr(assess_module, "record_event", lambda event: captured.append(event))
    response = await client.post("/v1/assess", json=ASSESS)
    assert response.status_code == 200
    assert captured and captured[0].topic == "assess" and captured[0].group_id == "g1"


@pytest.mark.asyncio
async def test_openapi_has_partner_examples(client: AsyncClient):
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schema = json.dumps(response.json())
    assert "/v1/assess" in schema and "/v1/ask" in schema and "/embed" in schema
    assert "800" in schema


def test_partner_cli_creates_key_once(partner_store, monkeypatch, capsys):
    monkeypatch.setattr("app.partners.cli.get_partner_store", lambda: partner_store)
    from app.partners import cli

    assert cli.main(["create", "--name", "CLI Partner", "--origin", "https://a.example"]) == 0
    out = capsys.readouterr().out
    assert "partner_id=1" in out and "api_key=rl_" in out
    # Kho lưu trữ chỉ có bản băm.
    partners = partner_store.list_all()
    assert partners[0].api_key_hash != out.split("api_key=")[1].split()[0]
