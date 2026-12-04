"""Create the public-safe projection before any new public Git object exists."""
from hashlib import sha256
import json
from pathlib import Path
import re


URL=re.compile(rb"https://(?:drive|docs)[.]google[.]com/[^\s\x80-\xff\x22\x27\x29\x5d<>]+")
ROOT=Path(__file__).resolve().parents[1]


def save(path,document):
    path.write_text(json.dumps(document,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def main():
    index=ROOT/"infra/migration_baseline.json"
    data=json.loads(index.read_bytes())
    archived=Path("deliveries/COMMAND/CTRL-E1-002_EXECUTION_HANDOFF_001/EXECUTION_HANDOFF.md")
    (ROOT/archived).unlink()
    data["source_retained"]=[r for r in data["source_retained"] if r["path"]!=archived.as_posix()]
    old={}
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or ".git" in p.parts or p.name in ("MANIFEST.json","migration_baseline.json"):
            continue
        original=p.read_bytes()
        scrubbed=URL.sub(b"[access-controlled archive locator]",original)
        if p.name=="assets.json":
            assets=json.loads(scrubbed)
            for entry in assets["files"].values():
                entry.pop("drive_id",None)
            scrubbed=(json.dumps(assets,ensure_ascii=False,indent=2)+"\n").encode()
        if scrubbed!=original:
            old[p.relative_to(ROOT).as_posix()]={
                "original_sha256":sha256(original).hexdigest(),"projected_sha256":sha256(scrubbed).hexdigest()
            }
            p.write_bytes(scrubbed)
    data["source_retained"]=[r for r in data["source_retained"] if r["path"] not in old]
    data["projected_state_sha256"]=sha256((ROOT/"03_STATE.json").read_bytes()).hexdigest()
    data["public_redacted_locators"]=old
    data["restricted_originals"]=[archived.as_posix()]
    save(index,data)
    print(f"Redacted archive locators in {len(old)} files and excluded the old confidential dispatch handoff")


if __name__=="__main__":
    main()
