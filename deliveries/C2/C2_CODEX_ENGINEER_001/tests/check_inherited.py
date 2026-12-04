"""Run the original RC2.7 verifier and retain its actual exit and nested receipts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root, output = args.calibration.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = output / "results"
    command = [sys.executable, "-X", "utf8", "-B", str(root / "验收/verify_rc27.py"), "--output-dir", str(results)]
    process = subprocess.run(command, cwd=root, capture_output=True)
    (output / "stdout.txt").write_bytes(process.stdout)
    (output / "stderr.txt").write_bytes(process.stderr)
    final = read(results / "final_verification.json")
    original = read(results / "inherited_integration/rc26_original_oracle_comparison.json")
    failure = next((row for row in final.get("commands", []) if row["exit_code"] != row["expected_exit_code"]), None)
    scoring = read(results / "rc21_scoring/rc21_scoring_summary.json")
    inherited = final.get("counts", {}).get("inherited", {})
    effective = inherited.get("rc26_effective_assertions", 0) + inherited.get("rc26_independent_effective_assertions", 0)
    summary = {
        "command": command, "cwd": str(root), "exit_code": process.returncode,
        "official_receipt": final.get("status"), "official_error": final.get("message"),
        "first_failed_child": failure, "scoring_error": scoring.get("message"),
        "official_checks": final.get("check_count"), "failed_official_checks": len(final.get("failed_checks", [])),
        "package_files_verified": final.get("package_files_verified"), "effective_assertions": effective,
        "original_match_count": original.get("matching_assertions"), "explicit_corrections": original.get("mismatching_assertions"),
        "affected_cases": original.get("corrected_case_count"), "correction_set_exact": original.get("exact_frozen_mismatch_set"),
        "original_files_preserved": final.get("baseline_protection", {}).get("unchanged_files"),
    }
    passed = (process.returncode == 0 and final.get("status") == "PASS" and not final.get("failed_checks")
              and summary["official_checks"] == 29997 and summary["package_files_verified"] == 11695
              and effective == 429 and summary["original_match_count"] == 421
              and summary["explicit_corrections"] == 8 and summary["affected_cases"] == 4
              and summary["original_files_preserved"] == 8886 and summary["correction_set_exact"] is True)
    summary["status"] = "PASS" if passed else "FAIL"
    (output / "replay_comparison.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=True))
    return process.returncode or (0 if passed else 1)


if __name__ == "__main__":
    raise SystemExit(main())

