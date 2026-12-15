"""One row per trial from the study archives, for comparing runs of the benchmark grid.

    python bench_report.py run_archives/bench_ht_4j1b_iter0001_results.jsonl [more.jsonl ...]
    python bench_report.py run_archives/*_results.jsonl --csv > report.csv
    python bench_report.py run_archives/*_results.jsonl --k 3     # repeatability per setup

After the table, trials are grouped by setup (study id, runner, skills, facility, model) with
n trials, c passes, pass@1 = c/n and, for --k, pass@k (at least one of k passes) and pass^k
(all k pass), the unbiased estimates from n >= k trials. A trial with no CHECK line counts
as not passed. When the trials quote a fit (poi_val), its mean and spread are shown too.

"passed" is the CHECK line as the agent quoted it (see BENCHMARK.md, "Scoring"):
trust it only after the grader has run the check itself. For a task the harness grades
itself (a negative control), its verdict is used instead; null there means the trial was
invalid, not failed.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from math import comb
from pathlib import Path

COLUMNS = [
    "file", "id", "runner", "skills", "facility", "model", "commit", "returncode",
    "passed", "num_turns", "tool_calls", "mcp_calls", "tool_errors", "skills_used", "reference_calls",
    "sensitive_calls", "secret_outputs", "tool_result_kchars", "largest_tool_result_kchars",
    "ref_before_output", "repeated_calls", "errors_recovered", "model_s", "tool_s",
    "input_tokens_total", "output_tokens", "total_cost_usd", "wall_s", "poi_val",
]
SETUP = ("id", "runner", "skills", "facility", "model")


def kchars(n):
    return None if n is None else round(n / 1000, 1)


def rows(path: Path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        m = record.get("metrics") or {}
        # A verdict the harness graded itself wins over what the agent quoted
        checks = m.get("checks_graded") or m.get("checks_reported") or ([m["check_reported"]] if m.get("check_reported") else [])
        passed = None
        if checks:
            # passed None in a check means the trial was invalid (e.g. a negative control whose credential worked)
            if any(isinstance(c, dict) and "passed" in c and c["passed"] is None for c in checks):
                passed = None
            else:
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
            "poi_val": next((c["poi_val"] for c in checks if isinstance(c, dict) and c.get("poi_val") is not None), None),
        }


def pass_at_k(n: int, c: int, k: int) -> float | None:
    """Chance that at least one of k trials passes, estimated from c passes in n trials."""
    return None if n < k else 1 - comb(n - c, k) / comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float | None:
    """Chance that all k trials pass, estimated from c passes in n trials: what a user relying on the agent needs."""
    return None if n < k else comb(c, k) / comb(n, k)


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f}"


def summary(table: list[dict], k: int) -> list[dict]:
    """One row per setup: pass counts, pass@1, pass@k, pass^k, and the spread of the fit."""
    groups: dict[tuple, list[dict]] = {}
    for row in table:
        groups.setdefault(tuple(row[c] for c in SETUP), []).append(row)
    out = []
    for key, trials in groups.items():
        n, c = len(trials), sum(1 for t in trials if t["passed"] is True)
        fits = [t["poi_val"] for t in trials if t["poi_val"] is not None]
        out.append(
            {
                **dict(zip(SETUP, key)),
                "n": n,
                "passed": c,
                "unscored": sum(1 for t in trials if t["passed"] is None),
                "pass@1": _fmt(c / n),
                f"pass@{k}": _fmt(pass_at_k(n, c, k)),
                f"pass^{k}": _fmt(pass_hat_k(n, c, k)),
                "fit_mean": f"{statistics.mean(fits):.4f}" if fits else "-",
                "fit_sd": f"{statistics.stdev(fits):.4f}" if len(fits) > 1 else "-",
            }
        )
    return out


def print_table(table: list[dict], columns: list[str]) -> None:
    widths = {c: max(len(c), *(len(str(r[c])) for r in table)) if table else len(c) for c in columns}
    print("  ".join(c.ljust(widths[c]) for c in columns))
    for r in table:
        print("  ".join(str(r[c]).ljust(widths[c]) for c in columns))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--csv", action="store_true", help="write CSV instead of a text table")
    parser.add_argument("--k", type=int, default=3, help="k for pass@k and pass^k in the per-setup summary (default 3)")
    args = parser.parse_args()

    table = [row for path in args.archives for row in rows(path)]
    if args.csv:
        writer = csv.DictWriter(sys.stdout, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(table)
        return 0
    print_table(table, COLUMNS)
    passed = [r["passed"] for r in table if r["passed"] is not None]
    print(f"\n{len(table)} trials, {sum(passed)} reported passed\n")
    setups = summary(table, args.k)
    print_table(setups, list(setups[0]) if setups else [])
    if any(s["n"] < args.k for s in setups):
        print(f"\npass@{args.k} and pass^{args.k} need at least {args.k} trials of a setup; '-' marks setups with fewer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
