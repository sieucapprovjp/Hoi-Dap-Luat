"""Test M8: golden set, harness với mock, gate, /v1/reliability."""

import json
from datetime import date
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.textnorm import normalize_no_diacritics
from app.llm.interface import MockEmbedder, MockLLMClient
from app.retrieval.hybrid import ChunkRecord
from eval.gate import evaluate_gate, main as gate_main
from eval.run import evaluate_cases, load_golden, main as run_main

GOLDEN = Path("eval/golden.jsonl")
CONTENT = "Hộ kinh doanh có doanh thu đến 1 tỷ đồng được miễn thuế theo quy định hiện hành."


class FixedEmbedder(MockEmbedder):
    async def embed(self, texts):
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


def fixture_records():
    return [
        ChunkRecord(
            id=1, so_hieu="01/2026", article="1", clause="2",
            content=CONTENT, content_norm=normalize_no_diacritics(CONTENT),
            embedding=(1.0, 0.0, 0.0, 0.0),
            effective_from=date(2026, 1, 1), effective_to=None, verified=True,
        )
    ]


def fixture_llm():
    return MockLLMClient(
        default_response={
            "answer": "Theo quy định hiện hành, hộ có doanh thu đến 1 tỷ đồng được miễn thuế.",
            "citations": [{"chunk_id": 1, "quote": "được miễn thuế theo quy định hiện hành"}],
            "insufficient": False,
        }
    )


def test_golden_set_shape_and_coverage():
    cases = load_golden(GOLDEN)
    assert len(cases) >= 10
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    assess_revenues = {
        c["input"]["revenue_million_vnd"]
        for c in cases
        if c["type"] == "assess" and c["input"].get("tax_year") == 2026
    }
    assert {0, 1000, 1001, 3000, 3001, 49999, 50000} <= assess_revenues
    assert any(
        c["type"] == "assess" and c["input"].get("tax_year") == 2025
        and c["expect"]["behavior"] == "refuse"
        for c in cases
    )
    assert sum(1 for c in cases if c["type"] == "out_of_scope") >= 2
    for case in cases:
        for key in ("behavior", "group_id", "must_include", "must_cite", "must_not_include"):
            assert key in case["expect"]


@pytest.mark.asyncio
async def test_evaluate_golden_with_fixture_corpus():
    result = await evaluate_cases(
        load_golden(GOLDEN),
        records=fixture_records(),
        llm=fixture_llm(),
        embedder=FixedEmbedder(),
    )
    metrics = result["metrics"]
    assert metrics["total_cases"] >= 10
    assert metrics["tier1_accuracy"] == 1.0
    assert metrics["tier2_accuracy"] == 1.0
    assert metrics["refusal_accuracy"] == 1.0
    assert metrics["trap_time_accuracy"] == 1.0
    assert metrics["cited_rate"] == 1.0
    failed = [c["id"] for c in result["cases"] if not c["passed"]]
    assert failed == [], f"ca trượt: {failed}"


def test_gate_pass_and_fail(tmp_path):
    report = tmp_path / "report.json"
    thresholds = tmp_path / "thresholds.json"
    thresholds.write_text(json.dumps({"tier1_accuracy": 0.9}), encoding="utf-8")

    report.write_text(json.dumps({"metrics": {"tier1_accuracy": 1.0}}), encoding="utf-8")
    assert gate_main(["--report", str(report), "--thresholds", str(thresholds)]) == 0

    report.write_text(json.dumps({"metrics": {"tier1_accuracy": 0.5}}), encoding="utf-8")
    assert gate_main(["--report", str(report), "--thresholds", str(thresholds)]) == 1

    ok, failures = evaluate_gate({"metrics": {}}, {"tier1_accuracy": 0.9, "_note": "bỏ qua"})
    assert not ok and failures


def test_gate_missing_report_fails(tmp_path):
    thresholds = tmp_path / "thresholds.json"
    thresholds.write_text("{}", encoding="utf-8")
    assert gate_main(["--report", str(tmp_path / "nope.json"), "--thresholds", str(thresholds)]) == 1


def test_run_main_writes_reports(tmp_path):
    golden = tmp_path / "golden.jsonl"
    golden.write_text(
        json.dumps({
            "id": "x1", "type": "assess",
            "input": {"revenue_million_vnd": 800, "tax_year": 2026},
            "expect": {"behavior": "answer", "group_id": "g1",
                       "must_include": None, "must_cite": None, "must_not_include": []},
            "as_of": "2026-11-09", "notes": "test",
        }, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    assert run_main(["--golden", str(golden), "--out-dir", str(out_dir)]) == 0
    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    assert report["metrics"]["tier1_accuracy"] == 1.0
    assert (out_dir / "report.md").is_file()


@pytest.mark.asyncio
async def test_reliability_endpoint_unmeasured_then_ok(client: AsyncClient, tmp_path, monkeypatch):
    from app.api.v1 import status as status_api

    monkeypatch.setattr(status_api, "REPORT_PATH", tmp_path / "missing.json")
    response = await client.get("/v1/reliability")
    assert response.status_code == 200
    assert response.json() == {
        "status": "chưa đo", "metrics": None, "run_at": None, "release_id": None
    }

    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps({
            "run_at": "2026-11-09T00:00:00+00:00",
            "release_id": "v-test",
            "metrics": {"tier1_accuracy": 1.0},
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(status_api, "REPORT_PATH", report_path)
    ok = await client.get("/v1/reliability")
    assert ok.json()["status"] == "ok"
    assert ok.json()["metrics"] == {"tier1_accuracy": 1.0}
    assert ok.json()["release_id"] == "v-test"
