"""Cổng phát hành M8: python -m eval.gate

Đọc báo cáo mới nhất (eval/report.json) và ngưỡng trong eval/thresholds.json.
Trả mã thoát khác 0 nếu thiếu báo cáo hoặc bất kỳ chỉ số nào dưới ngưỡng.
Các khóa ngưỡng bắt đầu bằng "_" bị bỏ qua (dùng cho ghi chú trong JSON).
"""

import argparse
import json
from pathlib import Path

DEFAULT_REPORT = Path("eval/report.json")
DEFAULT_THRESHOLDS = Path("eval/thresholds.json")


def evaluate_gate(report: dict, thresholds: dict) -> tuple[bool, list[str]]:
    metrics = report.get("metrics") or {}
    failures: list[str] = []
    for name, threshold in thresholds.items():
        if name.startswith("_") or not isinstance(threshold, (int, float)):
            continue
        actual = metrics.get(name)
        if actual is None:
            failures.append(f"{name}: thiếu trong báo cáo (ngưỡng {threshold})")
        elif actual < threshold:
            failures.append(f"{name}: {actual} < ngưỡng {threshold}")
    return (not failures), failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.gate")
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--thresholds", default=str(DEFAULT_THRESHOLDS))
    args = parser.parse_args(argv)

    report_path = Path(args.report)
    thresholds_path = Path(args.thresholds)
    if not report_path.is_file():
        print(f"GATE FAIL: không có báo cáo tại {report_path}. Hãy chạy python -m eval.run trước.")
        return 1
    if not thresholds_path.is_file():
        print(f"GATE FAIL: không có thresholds tại {thresholds_path}")
        return 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    thresholds = json.loads(thresholds_path.read_text(encoding="utf-8"))
    ok, failures = evaluate_gate(report, thresholds)
    metrics = report.get("metrics") or {}
    for name, threshold in thresholds.items():
        if name.startswith("_") or not isinstance(threshold, (int, float)):
            continue
        print(f"{name}: actual={metrics.get(name)} threshold={threshold}")
    if ok:
        print("GATE PASS")
        return 0
    print("GATE FAIL:")
    for failure in failures:
        print(f"- {failure}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
