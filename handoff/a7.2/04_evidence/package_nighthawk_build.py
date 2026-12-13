"""Package the fixed competition build inputs and the reviewed candidate supplement."""

import argparse
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from recover_nighthawk_vendor import SNAPSHOT, blobs, safe_name, tree


SUPPLEMENT_SHA256 = "dab0d9fdc67e656ae6d50075d090f47fea71f9b95afb14234657c031ac0bd060"
CANDIDATE = "3b2a7397cc6bab07b08c9be8cab6675fb61d7709"


def package(repo, supplement, destination):
    written = set()
    with supplement.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != SUPPLEMENT_SHA256:
            raise ValueError("Candidate supplement SHA-256 differs from the reviewed archive")
        stream.seek(0)
        with ZipFile(stream) as inputs, ZipFile(destination, "x") as out:
            def put(name, data, mode=0o100644):
                if not safe_name(name) or name.casefold() in written or mode not in (0o100644, 0o100755):
                    raise ValueError(f"Unexpected build input: {name}")
                written.add(name.casefold())
                info = ZipInfo(name)
                info.create_system, info.external_attr = 3, mode << 16
                out.writestr(info, data, compress_type=ZIP_DEFLATED)

            review = json.loads(inputs.read("source-review.json"))
            vendor = review["vendor"]
            paths = (".cargo", "kernel", "user", "Cargo.lock", "Cargo.toml", "Makefile", "rust-toolchain.toml")
            entries = tree(repo, SNAPSHOT, paths=paths)
            with blobs(repo) as read:
                for path, (oid, mode) in sorted(entries.items()):
                    put("source/" + path, read(oid), int(mode, 8))
                lock_hash = sha256(read(entries["Cargo.lock"][0])).hexdigest()
            if (review["commit"], review["lock_sha256"], review["candidates"][0]["commit"]) != (SNAPSHOT, lock_hash, CANDIDATE):
                raise ValueError("Supplement belongs to a different snapshot or candidate")
            for info in inputs.infolist():
                if info.filename.startswith("lib/"):
                    put("source/" + info.filename, inputs.read(info), info.external_attr >> 16)

            data = inputs.read(vendor["path"])
            if sha256(data).hexdigest() != vendor["sha256"]:
                raise ValueError("Vendor archive checksum mismatch")
            with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as crates:
                for member in crates:
                    if member.isdir():
                        continue
                    if not member.isfile() or not member.name.startswith("vendor/"):
                        raise ValueError(f"Unexpected vendor entry: {member.name}")
                    mode = 0o100755 if member.mode & 0o111 else 0o100644
                    put("source/" + member.name, crates.extractfile(member).read(), mode)

            provenance = dict(competition_commit=SNAPSHOT, candidate_commit=CANDIDATE, lock_sha256=lock_hash,
                              candidate_supplement_sha256=SUPPLEMENT_SHA256, vendor_tar_sha256=vendor["sha256"],
                              build_inputs=len(written), source_roots=list(paths), default_features=True)
            put("provenance.json", (json.dumps(provenance, indent=2) + "\n").encode())
            put("__main__.py", Path(__file__).with_name("verify_nighthawk_build.py").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--supplement", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix != ".pyz" or args.output.exists():
        parser.error("choose a new .pyz file")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # A sibling file inherits the release directory permissions when published on Windows.
    staged = args.output.with_name(f".{args.output.name}.{uuid4().hex}.tmp")
    try:
        package(args.repo, args.supplement, staged)
        with ZipFile(staged) as archive:
            if archive.testzip() is not None:
                raise ValueError("Packaged build input failed its CRC check")
        staged.rename(args.output)
    finally:
        staged.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
