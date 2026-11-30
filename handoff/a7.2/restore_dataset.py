"""Verify and restore a KernPrism A7.2 release asset."""
import argparse
import hashlib
import re
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


CHECKSUMS = "SHA256SUMS.txt"
SHA256 = re.compile(r"[0-9a-f]{64}")
MEMBER_PATH = re.compile(r"[A-Za-z0-9_.\-/]+")
CHUNK_SIZE = 1024 * 1024


def sha256_stream(stream):
    digest = hashlib.sha256()
    while chunk := stream.read(CHUNK_SIZE):
        digest.update(chunk)
    return digest.hexdigest()


def members(archive):
    manifest = archive.read(CHECKSUMS)
    checksums = {}
    folded_paths = {CHECKSUMS.casefold()}
    for line in manifest.decode("ascii").splitlines():
        checksum, sep, name = line.partition("  ")
        parts = name.split("/")
        if (
            not sep or not SHA256.fullmatch(checksum) or not MEMBER_PATH.fullmatch(name)
            or any(part in {"", ".", ".."} or part.endswith(".") for part in parts)
            or any(PurePosixPath(part).stem.upper() in {"CON", "PRN", "AUX", "NUL"}
                   or re.fullmatch(r"(COM|LPT)[1-9]", part.split(".")[0].upper()) for part in parts)
            or name.casefold() in folded_paths
        ):
            raise ValueError(f"Invalid checksum entry: {line!r}")
        checksums[name] = checksum
        folded_paths.add(name.casefold())
    names = archive.namelist()
    if len(names) != len(checksums) + 1 or set(names) != {*checksums, CHECKSUMS}:
        raise ValueError("ZIP members differ from the checksum manifest")
    if "version_manifest.json" not in checksums:
        raise ValueError("Version manifest missing")
    return manifest, checksums


def restore(archive_path, expected_sha256, output):
    expected_sha256 = expected_sha256.lower()
    if not SHA256.fullmatch(expected_sha256):
        raise ValueError("Expected a 64-digit SHA-256 value")
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    with archive_path.open("rb") as stream:
        if sha256_stream(stream) != expected_sha256:
            raise ValueError("Release ZIP SHA-256 mismatch")
        stream.seek(0)
        with ZipFile(stream) as archive:
            manifest, checksums = members(archive)
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".kp-", dir=output.parent) as temporary:
                dataset = Path(temporary) / "dataset"
                dataset.mkdir()
                for name, expected in checksums.items():
                    target = dataset.joinpath(*name.split("/"))
                    target.parent.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256()
                    with archive.open(name) as member, target.open("xb") as destination:
                        while chunk := member.read(CHUNK_SIZE):
                            destination.write(chunk)
                            digest.update(chunk)
                    if digest.hexdigest() != expected:
                        raise ValueError(f"Member SHA-256 mismatch: {name}")
                (dataset / CHECKSUMS).write_bytes(manifest)
                if output.exists():
                    raise FileExistsError(output)
                dataset.rename(output)
    return len(checksums)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="ZIP digest published with the Release")
    parser.add_argument("--output", type=Path, default=Path("kernprism_a7_2_data"))
    args = parser.parse_args()
    count = restore(args.archive, args.sha256, args.output)
    print(f"Verified and restored {count} payload files to {args.output}")
