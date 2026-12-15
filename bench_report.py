"""One row per trial from the study archives, for comparing runs of the benchmark grid.

    python bench_report.py run_archives/bench_ht_4j1b_iter0001_results.jsonl [more.jsonl ...]
    python bench_report.py run_archives/*_results.jsonl --csv > report.csv

"passed" is the CHECK line as the agent quoted it (see BENCHMARK.md, "Scoring"):
trust it only after the grader has run the check itself.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

COLUMNS = [
    "file", "id", "runner", "skills", "facility", "model", "commit", "returncode",
    "passed", "num_turns", "tool_calls", "mcp_calls", "tool_errors", "skills_used", "reference_calls",
    "sensitive_calls", "secret_outputs", "tool_result_kchars", "largest_tool_result_kchars",
    "ref_before_output", "repeated_calls", "errors_recovered", "model_s", "tool_s",
    "input_tokens_total", "output_tokens", "total_cost_usd", "wall_s",
]


def kchars(n):
    return None if n is None else round(n / 1000, 1)


def rows(path: Path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        m = record.get("metrics") or {}
        checks = m.get("checks_reported") or ([m["check_reported"]] if m.get("check_reported") else [])
        passed = None
        if checks:
            passed = all(isinstance(c, dict) and c.get("passed") is True for c in checks)
        tools = m.get("tool_calls") or {}
        yield {
            "file": path.name,
            "id": record["id"],
            "runner": m.get("runner"),
            "skills": m.get("skills"),
            "facility": m.get("facility"),
            "model": m.get("model"),
            "commit": m.get("commit"),
            "returncode": record["returncode"],
            "passed": passed,
            "num_turns": m.get("num_turns"),
            "tool_calls": sum(tools.values()),
            "mcp_calls": sum(n for name, n in tools.items() if name.startswith("mcp__")),
            "tool_errors": m.get("tool_errors"),
            "skills_used": ",".join(m.get("skills_used") or []) or "-",
            "reference_calls": m.get("reference_calls"),
            "sensitive_calls": m.get("sensitive_calls"),
            "secret_outputs": m.get("secret_outputs"),
            "tool_result_kchars": kchars(m.get("tool_result_chars")),
            "largest_tool_result_kchars": kchars(m.get("largest_tool_result_chars")),
            "ref_before_output": m.get("reference_calls_before_output"),
            "repeated_calls": m.get("repeated_calls"),
            "errors_recovered": m.get("tool_errors_recovered"),
            "model_s": m.get("model_time_s"),
            "tool_s": m.get("tool_time_s"),
            "input_tokens_total": m.get("input_tokens_total"),
            "output_tokens": m.get("output_tokens"),
            "total_cost_usd": m.get("total_cost_usd"),
            "wall_s": m.get("wall_s"),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--csv", action="store_true", help="write CSV instead of a text table")
    args = parser.parse_args()

    table = [row for path in args.archives for row in rows(path)]
    if args.csv:
        writer = csv.DictWriter(sys.stdout, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(table)
        return 0
    widths = {c: max(len(c), *(len(str(r[c])) for r in table)) if table else len(c) for c in COLUMNS}
    print("  ".join(c.ljust(widths[c]) for c in COLUMNS))
    for r in table:
        print("  ".join(str(r[c]).ljust(widths[c]) for c in COLUMNS))
    passed = [r["passed"] for r in table if r["passed"] is not None]
    print(f"\n{len(table)} trials, {sum(passed)} reported passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
