"""Compare histograms an agent produced with the AGC reference histograms.

This wraps cms_original_agc/validate_histograms.py, so every benchmark task uses
the same comparison as the AGC itself.
It adds two things: a choice of which histograms to compare, and a one-line JSON
verdict at the end, which an agent can read back.

Examples
--------
Task ht_4j1b, one histogram from one file:
    python benchmarks/check_histograms.py --histos histograms.root --files-per-sample 1 --only 4j1b_ttbar

The full AGC, all histograms from two files per sample:
    python benchmarks/check_histograms.py --histos histograms.root --files-per-sample 2
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import uproot

REPO = Path(__file__).resolve().parents[1]
AGC = REPO / "cms_original_agc"


def load_validator():
    """Load validate_histograms.py from the submodule, which is a script and not a package."""
    path = AGC / "validate_histograms.py"
    if not path.exists():
        sys.exit(f"{path} not found")
    spec = importlib.util.spec_from_file_location("validate_histograms", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference_path(files_per_sample: str) -> Path:
    path = AGC / "reference" / f"histos_{files_per_sample}_file_per_process.json"
    if not path.exists():
        available = sorted(p.name for p in (AGC / "reference").glob("histos_*.json"))
        sys.exit(f"No reference for {files_per_sample} files per sample. Available: {available}")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--histos", required=True, help="ROOT file written by the analysis")
    parser.add_argument("--files-per-sample", required=True, help="N_FILES_MAX_PER_SAMPLE of the run: 1, 2, 5, 10, 20, 50, 100, 200 or all")
    parser.add_argument("--only", nargs="*", help="compare only these histogram names")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    validator = load_validator()
    with open(reference_path(args.files_per_sample)) as f:
        reference = json.load(f)
    if args.only:
        missing = [name for name in args.only if name not in reference]
        if missing:
            sys.exit(f"Not in the reference: {missing}")
        reference = {name: reference[name] for name in args.only}

    with uproot.open(args.histos) as f:
        histos = validator.as_dict(f)

    errors = validator.validate(histos=histos, reference=reference, verbose=args.verbose)
    for name, messages in errors.items():
        print(name, *messages, sep="\n\t")

    verdict = {
        "passed": not errors,
        "compared": len(reference),
        "failed": sorted(errors),
        "reference": f"histos_{args.files_per_sample}_file_per_process.json",
    }
    print("CHECK " + json.dumps(verdict))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
