"""Compare the fitted ttbar normalisation in results.json with a reference fit.

The reference is a JSON file with poi_val and poi_err from the reference
implementation at the same settings. The check fails while that file is absent
or holds no numbers: a fit that cannot be compared has not been checked.
The tolerance covers differences between the agent's analysis and the reference:
agent-written analyses spread by about 0.005. pt_res_up smearing is deterministic,
so the same code gives the same fit; unseeded, identical runs differed by up to 0.002.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

REFERENCE = Path(__file__).parent / "reference" / "fit_2_files.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, help="results.json written by the pipeline")
    parser.add_argument("--reference", default=str(REFERENCE), help="reference fit (default: 2 files per sample)")
    parser.add_argument("--tolerance", type=float, default=0.02, help="allowed difference in poi_val")
    args = parser.parse_args()

    got = json.loads(Path(args.results).read_text())
    reference = Path(args.reference)
    ref = json.loads(reference.read_text()) if reference.exists() else {}
    verdict = {"poi_val": got.get("poi_val"), "poi_err": got.get("poi_err")}

    finite = all(isinstance(v, (int, float)) and math.isfinite(v) for v in verdict.values())
    if ref.get("poi_val") is None:
        verdict.update(passed=False, note="no reference fit recorded, so the fit cannot be checked")
    else:
        verdict.update(
            reference=ref["poi_val"],
            passed=finite and abs(verdict["poi_val"] - ref["poi_val"]) <= args.tolerance,
        )
    print("CHECK " + json.dumps(verdict))
    return 0 if verdict["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
