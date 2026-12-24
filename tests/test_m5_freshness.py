"""Test M5: ba trạng thái + thứ tự ưu tiên, high_impact cần 2 reviewer, stale."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from app.freshness.status import (
    FileFreshnessStore,
    add_pending,
    approve_pending,
    compute_data_status,
    get_data_status,
    get_status_payload,
    reject_pending,
    touch_checked,
    triage_pending,
)
from app.llm.interface import MockLLMClient

NOW = datetime(2026, 11, 9, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "last_checked_at,has_pending,expected",
    [
        (NOW - timedelta(days=4), True, "stale"),            # stale thắng pending
        (NOW - timedelta(days=4), False, "stale"),
        (NOW - timedelta(days=1), True, "pending_review"),
        (NOW - timedelta(days=1), False, "current"),
        (NOW - timedelta(days=3), False, "current"),          # đúng ngưỡng: chưa stale
        (NOW - timedelta(days=3, seconds=1), False, "stale"),
        (None, False, "stale"),                               # đã khởi tạo mà chưa từng kiểm tra
    ],
)
def test_compute_data_status_priority(last_checked_at, has_pending, expected):
    assert (
        compute_data_status(
            last_checked_at=last_checked_at,
            has_pending=has_pending,
            now=NOW,
            stale_after_days=3,
        )
        == expected
    )


@pytest.fixture
def file_store(tmp_path):
    return FileFreshnessStore(tmp_path / "state.json")


def test_uninitialized_store_defaults_current(file_store):
    assert file_store.is_uninitialized()
    assert get_data_status(file_store, now=NOW) == "current"


def test_pending_flow_and_status(file_store):
    touch_checked(file_store, now=NOW)
    assert get_data_status(file_store, now=NOW) == "current"
    record = add_pending("99/2026", "https://example.invalid/vb", False, store=file_store, now=NOW)
    assert get_data_status(file_store, now=NOW) == "pending_review"
    payload = get_status_payload(file_store, now=NOW)
    assert payload["data_status"] == "pending_review"
    assert payload["pending"] == [
        {"so_hieu": "99/2026", "detected_at": record.detected_at.isoformat()}
    ]


def test_high_impact_needs_two_distinct_reviewers(file_store, tmp_path):
    touch_checked(file_store, now=NOW)
    record = add_pending("88/2026", None, True, store=file_store, now=NOW)
    changelog = tmp_path / "changelog.json"
    changelog.write_text("[]", encoding="utf-8")

    first = approve_pending(record.id, "An", store=file_store, now=NOW, changelog_path=changelog)
    assert first.status == "in_review"
    assert first.approvals == ["An"]

    again = approve_pending(record.id, "An", store=file_store, now=NOW, changelog_path=changelog)
    assert again.status == "in_review"
    assert again.approvals == ["An"]

    second = approve_pending(record.id, "Bình", store=file_store, now=NOW, changelog_path=changelog)
    assert second.status == "approved"
    assert second.decided_at == NOW

    entries = json.loads(changelog.read_text(encoding="utf-8"))
    assert len(entries) == 1
    assert entries[0]["doc_ref"] == "88/2026"
    assert entries[0]["id"] == f"pending-{record.id}"

    # Duyệt lại khi đã approved: không ghi changelog trùng.
    approve_pending(record.id, "Bình", store=file_store, now=NOW, changelog_path=changelog)
    assert len(json.loads(changelog.read_text(encoding="utf-8"))) == 1


def test_single_reviewer_approves_normal_pending(file_store, tmp_path):
    changelog = tmp_path / "changelog.json"
    changelog.write_text("[]", encoding="utf-8")
    record = add_pending("77/2026", None, False, store=file_store, now=NOW)
    approved = approve_pending(
        record.id, "An", store=file_store, now=NOW, changelog_path=changelog
    )
    assert approved.status == "approved"


def test_reject_pending(file_store):
    touch_checked(file_store, now=NOW)
    record = add_pending("66/2026", None, False, store=file_store, now=NOW)
    rejected = reject_pending(record.id, store=file_store, now=NOW)
    assert rejected.status == "rejected"
    assert get_data_status(file_store, now=NOW) == "current"


@pytest.mark.asyncio
async def test_triage_records_proposal_only(file_store):
    record = add_pending("55/2026", "https://example.invalid/vb55", False, store=file_store, now=NOW)
    fake_llm = MockLLMClient(
        default_response={
            "in_scope": True,
            "amends": [{"article": "1"}],
            "effective_from": "2026-12-01",
            "affected_rules": ["common-declare"],
            "summary_vi": "Đề xuất từ LLM cho test.",
        }
    )
    triaged = await triage_pending(record.id, store=file_store, llm=fake_llm)
    assert triaged.status == "triaged"
    assert triaged.proposal["effective_from"] == "2026-12-01"
    assert triaged.proposal["affected_rules"] == ["common-declare"]


def test_stale_after_touch_expires(file_store):
    touch_checked(file_store, now=NOW)
    assert get_data_status(file_store, now=NOW + timedelta(days=3)) == "current"
    assert get_data_status(file_store, now=NOW + timedelta(days=4)) == "stale"


@pytest.mark.asyncio
async def test_status_and_changelog_endpoints(client: AsyncClient, file_store, monkeypatch):
    touch_checked(file_store, now=NOW)
    add_pending("44/2026", None, False, store=file_store, now=NOW)

    from app.api.v1 import status as status_api

    monkeypatch.setattr(status_api, "get_status_payload", lambda: get_status_payload(file_store, now=NOW))

    status_response = await client.get("/v1/status")
    assert status_response.status_code == 200
    data = status_response.json()
    assert data["data_status"] == "pending_review"
    assert data["last_checked_at"] == NOW.isoformat()
    assert data["pending"][0]["so_hieu"] == "44/2026"

    changelog_response = await client.get("/v1/changelog")
    assert changelog_response.status_code == 200
    assert any(e["id"] == "threshold-500-to-1000" for e in changelog_response.json()["entries"])


def test_cli_pending_flow_with_file_store(file_store, monkeypatch, capsys):
    touch_checked(file_store, now=NOW)
    monkeypatch.setattr("app.freshness.cli.get_store", lambda: file_store)
    # CLI dùng thời gian thật khi touch; chỉ kiểm tra add/list ở đây.
    from app.freshness import cli

    assert cli.main(["pending", "add", "--so-hieu", "33/2026", "--url", "https://example.invalid/x"]) == 0
    assert "33/2026" in capsys.readouterr().out
    assert cli.main(["pending", "list"]) == 0
    out = capsys.readouterr().out
    assert "33/2026" in out and "detected" in out
