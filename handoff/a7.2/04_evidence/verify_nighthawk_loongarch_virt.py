"""Build and boot the LoongArch QEMU adaptation in a fresh copy of the reviewed source."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from verify_nighthawk_boot import CANDIDATE, COMMIT, check_disk, checksum, run_profile
from verify_nighthawk_build import pinned_compiler, verify_target


BUNDLE_SHA256 = "6ab76c45be88925c254254dea19647a27da0f4df2b3847d7382344f344339af9"
PATCH = Path(__file__).with_name("nighthawk-loongarch-virt.patch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--disk", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--qemu", default="qemu-system-loongarch64")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    exe = shutil.which(args.qemu)
    if not exe:
        parser.error(f"LoongArch system emulator not found: {args.qemu}")
    tools, reason = pinned_compiler()
    if not tools:
        parser.error(reason)
    if checksum(args.bundle) != BUNDLE_SHA256:
        parser.error("expected the reviewed v2 offline build bundle")
    disk = args.disk.resolve()
    report = {"competition_commit": COMMIT, "candidate_commit": CANDIDATE,
              "profile": "loongarch64-qemu-virt-adapted", "bundle_sha256": BUNDLE_SHA256,
              "disk": check_disk(disk)}
    out = args.results.resolve() / f"loongarch-virt-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    out.mkdir(parents=True)
    print("Adapted build and boot report:", out, flush=True)
    patch = out / PATCH.name
    shutil.copyfile(PATCH, patch)
    report.update(patch=patch.name, patch_sha256=checksum(patch))
    # Keep Windows extended-length paths for extracting vendor/ but normal paths for Cargo.
    work_parent = str(out)
    if os.name == "nt":
        work_parent = "\\\\?\\UNC\\" + work_parent[2:] if work_parent.startswith("\\\\") else "\\\\?\\" + work_parent
    with TemporaryDirectory(prefix="src-", dir=work_parent) as work, ZipFile(args.bundle) as bundle:
        directory = out / Path(work).name
        for item in bundle.infolist():
            if item.filename.startswith("source/"):
                dest = Path(bundle.extract(item, work))
                dest.chmod(item.external_attr >> 16 & 0o777)
        source = directory / "source"
        # Run outside any enclosing user's Git checkout, including when the results are inside it.
        git_env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(directory)}
        subprocess.run(["git", "apply", "--no-index", str(patch)], cwd=source, env=git_env, check=True)
        if "qemu_virt = const" not in (source / "kernel/src/entry/loongarch64.rs").read_text(encoding="utf-8"):
            raise ValueError("LoongArch entry patch was not applied")
        built = verify_target(source, out, "loongarch64", tools, None, None, loongarch_qemu=True)
        report["build"] = built
        result = out / "adapted-result.json"
        if built["kernel"] == "built":
            binary = out / "kernel-la-qemu-adapted"
            (out / built["artifact"]).rename(binary)
            built["artifact"] = binary.name
        result.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if built["kernel"] != "built":
        print(built.get("reason"))
        return 1
    boot = run_profile("loongarch64", binary, disk, exe, out, args.timeout)
    boot["serial_sha256"] = checksum(out / boot["serial_log"])
    report["boot"] = boot
    result.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(boot["status"], boot.get("reason") or ", ".join(boot.get("observed", [])))
    return 0 if boot["status"] == "user_prompt" else 1


if __name__ == "__main__":
    raise SystemExit(main())
