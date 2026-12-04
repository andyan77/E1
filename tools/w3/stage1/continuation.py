"""Read-only projections from the D023/D025/D029/D030 authority records."""
from collections import Counter, defaultdict
from pathlib import Path
import re
from zipfile import ZipFile

from restore import read, require, save, sha


W3 = "deliveries/W3/W3_CODEX_ENGINEER_03_001"


class Continuation:
    def __init__(self, main, professional, archive_evidence):
        d = read(main / "deliveries/COMMAND/CTRL-E1-003_HANDOFF_001/handoff_record.json")
        require(d["authority"] == "USER_AUTHORIZATION" and d["decision_id"] == "D029"
                and d["published_revision"] == 22 and d["current_commander_session"] == "CTRL-E1-003",
                "Invalid D029 succession")
        self.intake = read(main / W3 / "round5_raw_intake.json")
        require(self.intake["archived_by"] == d["current_commander_session"]
                and self.intake["baseline_revision"] == d["published_revision"], "D030 seal provenance")
        import json
        with ZipFile(professional / "originals/D023.zip") as initial:
            original_map = json.loads(initial.read("format_projection.json"))
        first_seals = read(main / W3 / "initial_review_seal_D023.json")
        require(sha(professional / "originals/D023.zip") == first_seals["archive_sha256"], "D023 format archive")
        self.actor_map = {(a["window"],a["answers_sha256"],a["raw"]): a["canonical"] for a in original_map["actor_types"]}
        self.pair_map = {(a["case_id"],a["answers_sha256"]): a for a in original_map["conditional_branches"]}
        order = read(main / W3 / "round2_retry_seal_D025.json")
        self.order_notes = defaultdict(list)
        for seal in order["sealed_rounds"]:
            for note in seal["condition_branch_format_notes"]:
                self.order_notes[note["case_id"],seal["answers_sha256"]].append(note)
        checkpoint = read(main / W3 / "w3_engineering_checkpoint.json")
        self.locations = {(a["case_id"],a["answers_sha256"],a["original"]): a["projected"]
                          for a in checkpoint["evidence_format_projections"]}
        self.audit = read(archive_evidence / "archive_verification.json")
        self.seals = {s["package_id"]:s for s in self.audit["rounds"]}
        self.owners = {r["case_id"]:r for r in read(archive_evidence / "actual_ownership_and_raw_directions.json")}
        self.projections = []
        self.used_locations = set()

    def sealer(self, seal, pack):
        require(seal == self.seals[pack["package_id"]], "Seal differs from verified historical intake")
        if pack["round"] != "PRIORITY":
            return seal["sealed_by"] == "CTRL-E1-002"
        record = self.intake["round5"][pack["window"]+"-05"]
        return (seal["sealed_by"] == self.intake["archived_by"] and seal["sealed_at"] == self.intake["archived_at"]
                and seal["answers_sha256"] == record["answers_sha256"] and seal["package_id"] == record["package_id"])

    def reviewer(self, raw, seal, pack):
        require(raw == self.seals[pack["package_id"]]["reviewer"], "Reviewer differs from verified raw envelope")
        actor = self.actor_map.get((pack["window"],seal["answers_sha256"],raw["actor_type"]),raw["actor_type"])
        window = raw["window"]
        if pack["round"] == "PRIORITY":
            require(window == pack["window"]+"-05", "Last-round reported window label")
            window = pack["window"]
        if actor != raw["actor_type"] or window != raw["window"]:
            self.projections.append({"type": "envelope", "answers_sha256": seal["answers_sha256"],
                                     "raw_actor_type": raw["actor_type"], "canonical_actor_type": actor,
                                     "reported_window": raw["window"], "sequence": window})
        return {**raw, "actor_type":actor, "window":window}

    def evidence(self, answer, digest):
        locations = []
        for place in answer["evidence_positions"]:
            key = (answer["case_id"],digest,place) if isinstance(place,str) else None
            if key not in self.locations:
                locations.append(place)
                continue
            self.used_locations.add(key)
            locations.extend(self.locations[key])
            self.projections.append({"type":"evidence_positions", "case_id":answer["case_id"],
                                     "answers_sha256":digest,"original":place,"canonical":self.locations[key]})
        return {**answer,"evidence_positions":locations}

    def professional_record(self, answer, record, third, digest, validate):
        key = answer["case_id"], digest
        if key in self.pair_map:
            entry = self.pair_map[key]
            require(record["condition_branches"] == entry["raw_condition_branches"], "D023 branch text changed")
            replacement = entry["read_only_pair_branches"]
            output = validate({**record, "condition_branches":replacement})
            self.projections.append({"type":"D023_pair_view", "case_id":key[0],"answers_sha256":digest,
                                     "original":record["condition_branches"],"pair_view":replacement,
                                     "preserved_no_choice":entry["current_no_choice_branch_original"]})
            return output, "C2_VALID_WITH_D023_PROJECTION"
        if key not in self.order_notes:
            return validate(record), "C2_VALID_AS_SUBMITTED"

        notes = self.order_notes[key]
        branches = record["condition_branches"]
        require(record["decision_kind"] == "CONDITIONAL" and record["preference"] is None
                and isinstance(branches,dict) and branches, "D025 conditional branch mismatch")
        for note in notes:
            original = branches[note["branch"]]
            candidate = original["chosen_material_id"] if isinstance(original,dict) else original
            require(candidate == note["material_id"] and candidate in (None,third), "D025 registered exception differs")
        ids = set(record["material_ids"]) | {third,None}
        for condition, branch in branches.items():
            candidate = branch["chosen_material_id"] if isinstance(branch,dict) else branch
            require(condition.strip() and candidate in ids, "Out-of-scope condition branch")
        try:
            validate(record)
        except (ValueError, TypeError) as error:
            require(str(error) in ("Conditional judgment requires distinct in-scope branches",
                                   "unhashable type: 'dict'"), "Unexpected original C2 failure")
            self.projections.append({"type":"D025_outside_C2_pair_representation","case_id":key[0],
                                     "answers_sha256":digest,"original":branches,"registered_exceptions":notes,
                                     "c2_error":str(error),"derived_direction":"NO_SINGLE_PREFERENCE"})
            return record, "C2_RAW_SCHEMA_REJECTED_RETAINED_AS_CONDITIONAL"
        raise ValueError("D025 historical C2 rejection unexpectedly disappeared")

    def owner(self, case_id, digest):
        row = self.owners[case_id]
        require(row["answers_sha256"] == digest, "Actual owner/answer SHA-256 mismatch")
        return {"actual_owner":row["owner"],"actual_owner_kind":row["owner_kind"],"round":row["round"]}

    def write(self, out, chosen):
        require(set(self.locations) == self.used_locations, "Not all D030 evidence projections were consumed")
        records = [{"window":w,"family_id":f,"condition":c,**row} for (w,f,c),row in chosen.items()]
        save(out, {"status":"FIT_FOR_FROZEN_RECOMPUTATION_INPUT",
                   "professional_recalculation":"NOT_RUN",
                   "rows":records, "projections":self.projections,
                   "c2_shape_counts":dict(Counter(r["c2_shape"] for r in records)),
                   "evidence_bound_by_sequence":dict(Counter(r["window"] for r in records if r["evidence_bound"]))})
