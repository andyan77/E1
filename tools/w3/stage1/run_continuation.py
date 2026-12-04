"""Validate W3 source intake, or apply frozen CTRL-E1-003 findings using D021/C2."""
import argparse
from pathlib import Path

from continuation import Continuation
from recompute import coverage, load_c2, recalculation, stage_raw
from restore import read, require, save, sha


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("main", "professional", "coordinator", "evidence", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--professional-findings", type=Path)
    p.add_argument("--frozen-sha256", help="Findings digest verified against the formal CTRL-E1-003 freeze")
    args = p.parse_args()
    require((args.professional_findings is None) == (args.frozen_sha256 is None), "Frozen findings and authority are both required")
    engine, sources = load_c2(args.coordinator / "accepted_c2")
    config = read(args.coordinator / "recalculation_config.json")
    mapping = read(args.coordinator / "anonymous_mapping.json")
    coverage(mapping, config, engine)
    adapter = Continuation(args.main, args.professional, args.evidence)
    seals = read(args.evidence / "sealed_rounds.json")
    chosen = stage_raw(seals, mapping, engine, sources, args.evidence, adapter)
    if args.professional_findings is None:
        adapter.write(args.output, chosen)
        return
    require(sha(args.professional_findings) == args.frozen_sha256.lower(),
            "Findings digest differs from the CTRL-E1-003 freeze")
    reviews = read(args.professional_findings)
    result = recalculation(config, chosen, reviews)
    # The frozen calculator names these groups reviewers. These are sequence results.
    result["sequences"] = result.pop("reviewers")
    result["both_sequences_meet_configured_gates"] = result.pop("both_individual_reviewers_meet_all_gates")
    findings = {(f["window"],f["anonymous_case_id"]):f for f in reviews["findings"]}
    result["input_findings"] = [
        {**row, "professional_finding": findings[row["window"],case_id]}
        for case_id,row in adapter.owners.items()
    ]
    result["registered_independent_subreview"] = adapter.audit["independent_subreview"]
    result["professional_findings_sha256"] = sha(args.professional_findings)
    save(args.output, result)


if __name__ == "__main__":
    main()
