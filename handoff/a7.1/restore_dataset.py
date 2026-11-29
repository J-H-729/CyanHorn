"""Restore the verified KernPrism A7.1 public dataset from GitHub files."""
import argparse
import hashlib
import json
import tempfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent


def safe_path(root, value):
    relative = PurePosixPath(value)
    if relative.is_absolute() or ".." in relative.parts or "\\" in value or ":" in value:
        raise ValueError(f"Unsafe relative path: {value}")
    return root.joinpath(*relative.parts)


def restore(output):
    index = json.loads((HERE / "04_evidence" / "dataset_layout.json").read_text(encoding="utf-8"))
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".kp-", dir=output.parent) as temp:
        dataset = Path(temp) / "dataset"
        dataset.mkdir()
        for record in index["files"]:
            target = safe_path(dataset, record["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with target.open("xb") as out:
                for piece in record["parts"]:
                    path = safe_path(HERE, piece)
                    with path.open("rb") as stream:
                        while chunk := stream.read(1024 * 1024):
                            out.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
            if size != record["size_bytes"] or digest.hexdigest() != record["sha256"]:
                raise ValueError(f"Integrity check failed: {record['path']}")
        dataset.rename(output)
    print(f"Verified and restored {len(index['files'])} files: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("kernprism_a7_1_data"))
    restore(parser.parse_args().output)

