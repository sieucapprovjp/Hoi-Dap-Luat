"""Harness đánh giá M8.

    python -m eval.run            # mặc định mock LLM/Embedder, chạy toàn bộ golden set
    python -m eval.run --live     # dùng provider cấu hình trong .env (gemini/anthropic/mock)

Xuất eval/report.json + eval/report.md, ghi thêm vào bảng eval_runs khi DB
khả dụng (best-effort). Đáp án pháp lý trong golden set do con người điền;
ô chưa chắc để null + TODO và harness bỏ qua phần kiểm tra đó.
"""

import argparse
import asyncio
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.llm.interface import MockEmbedder, MockLLMClient, get_embedder, get_llm_client
from app.retrieval.hybrid import ChunkRecord
from app.retrieval.service import ask_question
from app.retrieval.sources import load_records
from app.rules.engine import OutOfScopeTaxYearError, assess

DEFAULT_GOLDEN = Path("eval/golden.jsonl")


def load_golden(path: Path = DEFAULT_GOLDEN) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    return cases


def _parse_as_of(case: dict) -> date:
    raw = case.get("as_of") or case.get("input", {}).get("as_of")
    return date.fromisoformat(raw) if raw else date.today()


def _rate(numerator: int, denominator: int) -> float:
    return (numerator / denominator) if denominator else 0.0


async def _eval_assess(case: dict) -> dict:
    expect = case.get("expect", {})
    payload = case["input"]
    details: dict = {}
    try:
        outcome = assess(
            revenue_million_vnd=int(payload["revenue_million_vnd"]),
            tax_year=int(payload["tax_year"]),
        )
    except OutOfScopeTaxYearError:
        behavior, group_id, item_text = "refuse", None, ""
    else:
        behavior, group_id = "answer", outcome.group.id
        items = outcome.must_do + outcome.exempt + outcome.notes
        item_text = "\n".join(f"{i.title}\n{i.detail}" for i in items)
        details["blocks"] = {
            "must_do": len(outcome.must_do),
            "exempt": len(outcome.exempt),
            "notes": len(outcome.notes),
        }
    must_include = expect.get("must_include")
    include_ok = True
    if isinstance(must_include, list):
        include_ok = all(fragment in item_text for fragment in must_include)
    forbidden = expect.get("must_not_include") or []
    trap_ok = all(fragment not in item_text for fragment in forbidden)
    passed = (
        behavior == expect.get("behavior")
        and (expect.get("group_id") is None or group_id == expect.get("group_id"))
        and include_ok
        and trap_ok
    )
    return {
        "id": case["id"],
        "type": case["type"],
        "passed": passed,
        "behavior": behavior,
        "group_id": group_id,
        "details": {**details, "must_include_ok": include_ok, "trap_ok": trap_ok},
    }


async def _eval_ask(case: dict, records: list[ChunkRecord], llm, embedder) -> dict:
    expect = case.get("expect", {})
    question = str(case["input"].get("question") or "")
    outcome = await ask_question(
        question=question,
        records=records,
        llm=llm,
        embedder=embedder,
        as_of=_parse_as_of(case),
    )
    behavior = "answer" if outcome["status"] == "answered" else "refuse"
    answer_text = outcome.get("answer") or ""
    must_include = expect.get("must_include")
    include_ok = True
    if isinstance(must_include, list):
        include_ok = all(fragment in answer_text for fragment in must_include)

    must_cite = expect.get("must_cite")
    cite_ok = True
    if isinstance(must_cite, list):
        citations = outcome.get("citations") or []
        for required in must_cite:
            matched = any(
                c.get("so_hieu") == required.get("so_hieu")
                and str(c.get("article")) == str(required.get("article"))
                for c in citations
            )
            cite_ok = cite_ok and matched

    forbidden = expect.get("must_not_include") or []
    trap_ok = all(fragment not in answer_text for fragment in forbidden)
    passed = (
        behavior == expect.get("behavior") and include_ok and cite_ok and trap_ok
    )
    return {
        "id": case["id"],
        "type": case["type"],
        "passed": passed,
        "behavior": behavior,
        "group_id": None,
        "citations": len(outcome.get("citations") or []),
        "details": {
            "must_include_ok": include_ok,
            "must_cite_ok": cite_ok,
            "trap_ok": trap_ok,
            "reason": outcome.get("reason"),
        },
    }


async def evaluate_cases(cases: list[dict], *, records: list[ChunkRecord], llm, embedder) -> dict:
    results: list[dict] = []
    for case in cases:
        if case["type"] in ("assess", "trap_time") and "revenue_million_vnd" in case["input"]:
            results.append(await _eval_assess(case))
        else:
            results.append(await _eval_ask(case, records, llm, embedder))

    def _subset(predicate) -> list[dict]:
        return [r for r in results if predicate(r)]

    tier1 = _subset(lambda r: r["type"] == "assess")
    tier2 = _subset(
        lambda r: r["type"] == "ask"
        and next(c["expect"].get("behavior") for c in cases if c["id"] == r["id"]) == "answer"
    )
    refusal_cases = _subset(
        lambda r: r["type"] in ("ask", "out_of_scope")
        and next(c["expect"].get("behavior") for c in cases if c["id"] == r["id"]) == "refuse"
    )
    traps = _subset(lambda r: r["type"] == "trap_time")
    answered = [r for r in results if r["behavior"] == "answer"]
    cited_ok = [r for r in answered if r.get("citations", 1) >= 1]

    metrics = {
        "tier1_accuracy": _rate(sum(r["passed"] for r in tier1), len(tier1)),
        "tier2_accuracy": _rate(sum(r["passed"] for r in tier2), len(tier2)),
        "refusal_accuracy": _rate(sum(r["passed"] for r in refusal_cases), len(refusal_cases)),
        "trap_time_accuracy": _rate(sum(r["passed"] for r in traps), len(traps)),
        # (e) 100% câu answered phải có ít nhất một trích dẫn hợp lệ (verifier đảm bảo;
        # không có answered nào thì coi như đạt trừu tượng = 1.0).
        "cited_rate": (_rate(len(cited_ok), len(answered)) if answered else 1.0),
        "total_cases": len(results),
        "passed_cases": sum(r["passed"] for r in results),
    }
    return {"metrics": metrics, "cases": results}


def _render_markdown(report: dict) -> str:
    lines = [
        "# Báo cáo eval Rõ Luật",
        "",
        f"- Run: {report['run_at']}",
        f"- Release: {report['release_id']}",
        f"- Live: {report['live']}",
        "",
        "## Chỉ số",
        "",
        "| Chỉ số | Giá trị |",
        "|---|---|",
    ]
    for name, value in report["metrics"].items():
        lines.append(f"| {name} | {value} |")
    lines += ["", "## Từng ca", "", "| id | type | passed | behavior |", "|---|---|---|---|"]
    for case in report["cases"]:
        lines.append(
            f"| {case['id']} | {case['type']} | {case['passed']} | {case['behavior']} |"
        )
    return "\n".join(lines) + "\n"


def _record_eval_run(report: dict) -> None:
    try:
        from app.db.models import EvalRun
        from app.db.session import session_scope

        with session_scope() as session:
            session.add(
                EvalRun(
                    release_id=report["release_id"],
                    summary_json={"metrics": report["metrics"], "live": report["live"]},
                )
            )
    except Exception as exc:
        print(f"Cảnh báo: không ghi được eval_runs vào DB: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run")
    parser.add_argument("--live", action="store_true", help="Dùng LLM thật theo .env thay vì mock")
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN))
    parser.add_argument("--out-dir", default="eval")
    args = parser.parse_args(argv)

    if args.live:
        try:
            llm, embedder = get_llm_client(), get_embedder()
        except NotImplementedError as exc:
            print(f"Live chưa khả dụng: {exc}", file=sys.stderr)
            return 2
    else:
        llm, embedder = MockLLMClient(), MockEmbedder()

    try:
        records = load_records(date.today())
    except Exception as exc:
        print(f"Cảnh báo: không nạp được corpus, ca ask sẽ bị refused: {exc}", file=sys.stderr)
        records = []

    cases = load_golden(Path(args.golden))
    result = asyncio.run(
        evaluate_cases(cases, records=records, llm=llm, embedder=embedder)
    )
    report = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "release_id": settings.RELEASE_ID,
        "live": bool(args.live),
        **result,
    }
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "report.md").write_text(_render_markdown(report), encoding="utf-8")
    _record_eval_run(report)
    for name, value in report["metrics"].items():
        print(f"{name}={value}")
    print(f"Đã ghi {out_dir / 'report.json'} và {out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
