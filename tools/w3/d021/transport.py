"""Recreate the ten exact review ZIPs using D020's already archived media bytes."""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
from zipfile import ZipFile, ZIP_STORED

from restore import read, require, save, sha


PREFIX = "W3_MATERIAL_AUTHOR_04_001/reviewer_payload/"
POOL_SHA = "397c3ef30a5fbc56d79eb9c23ada975f9646b075f3724ce61cef9e40d1339bb7"


def copy_bytes(src,dst,count):
    for start in range(0,count,1024*1024):
        n=min(count-start,1024*1024)
        data=src.read(n)
        require(len(data)==n,"Premature end of binary transport")
        dst.write(data)


def build(mapping, packages, target):
    target.mkdir(exist_ok=False,parents=True)
    records=[]
    for review in read(mapping)["rounds"]:
        filename=review["file"]
        expected={}
        for case in review["cases"]:
            for item in case["works"]:
                for page in item["pages"]:
                    expected[page["output_relpath"]]=(page["source_relpath"],page["output_sha256"])
            for e in case["evidence"]:
                if e["type"]=="original":
                    expected[e["output_path"]]=(e["original_path"],e["sha256"])
        basis=packages/filename
        skeleton=filename+".skeleton"
        blocks=[]
        require(sha(basis)==review["sha256"],"Review ZIP bytes changed")
        with ZipFile(basis) as zipfile, basis.open("rb") as src, (target/skeleton).open("xb") as dst:
            end=0
            for info in sorted(zipfile.infolist(),key=lambda x:x.header_offset):
                if info.filename not in expected:continue
                require(info.compress_type==ZIP_STORED and info.file_size==info.compress_size,"Page segment is not raw")
                src.seek(info.header_offset)
                hdr=src.read(30)
                require(hdr[:4]==b"PK\x03\x04","Local ZIP record missing")
                n, x=struct.unpack_from("<HH",hdr,26)
                start=info.header_offset+30+n+x
                src.seek(end)
                copy_bytes(src,dst,start-end)
                original, digest=expected[info.filename]
                blocks.append({"offset":start,"length":info.file_size,"member":PREFIX+original,"sha256":digest})
                end=start+info.file_size
            require(len(blocks)==len(expected),"Not all media segments located")
            src.seek(end)
            copy_bytes(src,dst,review["bytes"]-end)
        records.append({"filename":filename,"skeleton":skeleton,"bytes":review["bytes"],
                        "sha256":review["sha256"],"skeleton_sha256":sha(target/skeleton),"blocks":blocks})
    save(target/"transport_manifest.json",{"source_media_zip_sha256":POOL_SHA,"archives":records})


def recover(transport,pool,output):
    require(sha(pool)==POOL_SHA,"Exact D020 source archive required")
    output.mkdir(exist_ok=False,parents=True)
    manifest=read(transport/"transport_manifest.json")
    require(manifest["source_media_zip_sha256"]==POOL_SHA,"Unexpected transport basis")
    checked=[]
    with ZipFile(pool) as media:
        for entry in manifest["archives"]:
            filename=entry["filename"]
            skeleton=entry["skeleton"]
            require(Path(filename).name==filename and Path(skeleton).name==skeleton, "Unexpected transport path")
            skeleton=transport/skeleton
            require(sha(skeleton)==entry["skeleton_sha256"],"Transport skeleton hash mismatch")
            dst=output/filename
            with skeleton.open("rb") as src, dst.open("xb") as out:
                for piece in entry["blocks"]:
                    copy_bytes(src,out,piece["offset"]-out.tell())
                    value=media.read(piece["member"])
                    require(len(value)==piece["length"] and hashlib.sha256(value).hexdigest()==piece["sha256"],
                            f"Original media member changed: {piece['member']}")
                    out.write(value)
                shutil.copyfileobj(src,out)
            require(dst.stat().st_size==entry["bytes"] and sha(dst)==entry["sha256"],f"Review ZIP restore mismatch: {filename}")
            checked.append({"file":filename,"sha256":entry["sha256"],"bytes":entry["bytes"]})
    return checked


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest="command",required=True)
    a=commands.add_parser("build")
    for k in ("mapping","packages","transport"): a.add_argument(k,type=Path)
    a=commands.add_parser("recover")
    for k in ("transport","pool","output","evidence"): a.add_argument(k,type=Path)
    args=p.parse_args()
    if args.command=="build": build(args.mapping,args.packages,args.transport)
    else:
        rows=recover(args.transport,args.pool,args.output)
        save(args.evidence,{"status":"PASS","source_media_sha256":POOL_SHA,"verified_zip_count":len(rows),"archives":rows})
        print(f"PASS | {len(rows)} exact independent review ZIPs rebuilt")

