"""Run the two release builds from the self-contained NightHawkOS candidate .pyz."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile


ARCHES = {
    "riscv64": ("riscv64gc-unknown-none-elf", 243, "elf64lriscv", "kernel-rv"),
    "loongarch64": ("loongarch64-unknown-none", 258, "elf64loongarch", "kernel-la"),
}
CHANNEL = "nightly-2025-01-18"
BOARD_DTB = "board/loongarch/ls2k1000_dp.dtb"


def elf_evidence(path, machine, expected_type):
    data = path.read_bytes()
    if len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError(f"{path.name}: expected little-endian ELF64")
    kind, actual_machine = struct.unpack_from("<HH", data, 16)
    if (kind, actual_machine) != (expected_type, machine):
        raise ValueError(f"{path.name}: unexpected ELF type {kind} or machine {actual_machine}")
    entry, phoff = struct.unpack_from("<QQ", data, 24)
    if expected_type == 2:
        size, count = struct.unpack_from("<HH", data, 54)
        if size < 56 or phoff + size * count > len(data):
            raise ValueError(f"{path.name}: invalid program headers")
        for offset in range(phoff, phoff + size * count, size):
            segment, flags, start, vaddr, _, file_size = struct.unpack_from("<IIQQQQ", data, offset)
            if segment == 1 and flags & 1 and vaddr <= entry < vaddr + file_size and start + file_size <= len(data):
                break
        else:
            raise ValueError(f"{path.name}: entry point outside loaded executable code")
    return dict(machine=machine, elf_type=kind, entry=hex(entry), bytes=len(data), sha256=sha256(data).hexdigest())


def command(args, cwd, env, log):
    print("+", subprocess.list2cmdline([str(arg) for arg in args]), file=log, flush=True)
    subprocess.run(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)


def cargo_error(path, fallback):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    first = next((s for s in lines if s.startswith(("error:", "error["))), str(fallback))
    detail = next((s.strip() for s in lines if "LNK2019:" in s or "undefined symbol:" in s), "")
    return first + ("\n" + detail if detail else "")


def pinned_compiler():
    rustup = shutil.which("rustup")
    if not rustup:
        return None, "rustup was not found on PATH"
    tools = {}
    for name in ("cargo", "rustc"):
        result = subprocess.run([rustup, "which", "--toolchain", CHANNEL, name], capture_output=True)
        if result.returncode:
            return None, result.stderr.decode(errors="replace").strip() or f"{CHANNEL}: missing {name}"
        tools[name] = os.fsdecode(result.stdout.strip())
    return tools, None


def verify_target(root, output, arch, tools, reason, linker, *, loongarch_qemu=False):
    triple, machine, emulation, kernel_name = ARCHES[arch]
    row = {"target": triple, "kernel": "not_built", "kernel_features": "qemu" if loongarch_qemu else "default"}
    env = {**os.environ, "CARGO_NET_OFFLINE": "true", "CARGO_HOME": str(root.parent / "cargo-home"),
           "CARGO_TARGET_DIR": str(root / "target"), "RUSTUP_TOOLCHAIN": CHANNEL, "RUSTFLAGS": "-Awarnings",
           "ARCH": arch, "TARGET": triple, "MODE": "release", "BOARD": "qemu", "LOG": "", "DEBUG": "",
           "SMP": "1", "TESTCASE_LIBC": "musl", "SUBMIT": "false"}
    profile_name = f"{arch}-qemu" if loongarch_qemu else arch
    path = output / f"{profile_name}.log"
    with path.open("w", encoding="utf-8") as log:
        if linker:
            lib = root / f"vendor/lwext4_rust/c/lwext4/liblwext4-{arch}.a"
            obj = root.parent / f"lwext4-{arch}.o"
            try:
                command([linker, "-m", emulation, "-r", "--whole-archive", lib, "-o", obj], root, env, log)
                row["lwext4_relocatable"] = elf_evidence(obj, machine, 1)
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                row["lwext4_link_error"] = str(exc)
        if arch == "loongarch64" and not loongarch_qemu:
            dtb = root / BOARD_DTB
            row["board_dtb_sha256"] = sha256(dtb.read_bytes()).hexdigest() if dtb.is_file() else None
            if not dtb.is_file():
                print(f"Default board feature requires {BOARD_DTB}; file absent.", file=log)
        if tools is None:
            print(reason, file=log)
            return {**row, "kernel": "blocked_toolchain", "reason": reason}
        env["RUSTC"] = tools["rustc"]
        env["PATH"] = str(Path(tools["cargo"]).parent) + os.pathsep + env.get("PATH", "")
        try:
            compiler = subprocess.check_output([tools["rustc"], "-vV"], env=env).decode()
            print(compiler, file=log, flush=True)
            row["compiler"] = compiler.splitlines()[0]
            if any(line.startswith("host: ") and line.endswith("-windows-msvc") for line in compiler.splitlines()):
                # The host script uses only config::mm constants. Drop its unused kernel symbol references.
                env["CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_OPT_LEVEL"] = "2"
                row["host_build_override_opt_level"] = 2
            # The competition sub-Makefiles build user programs first, then embed them in the kernel.
            for member in ("user", "kernel"):
                row["stage"] = member
                args = [tools["cargo"], "build", "--release", "--target", triple, "--frozen"]
                if member == "kernel" and loongarch_qemu:
                    args.extend(["--no-default-features", "--features", "qemu"])
                command(args, root / member, env, log)
                if member == "user":
                    row["user"] = "built"
            kernel = root / "target" / triple / "release/kernel"
            row["elf"] = elf_evidence(kernel, machine, 2)
            artifact = kernel_name + ("-qemu" if loongarch_qemu else "")
            shutil.copyfile(kernel, output / artifact)
            row["artifact"] = artifact
            row["kernel"] = "built"
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            row.update(kernel="failed", reason=cargo_error(path, exc))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path.cwd(), help="Parent directory for a new results folder.")
    parser.add_argument("--linker", help="Optional path to ld.lld to verify the two native archives independently.")
    parser.add_argument("--board-dtb", type=Path, help="Optional LS2K1000 DP device tree supplied for this build.")
    parser.add_argument("--loongarch-qemu", action="store_true", help="Also build the upstream LoongArch qemu feature separately.")
    args = parser.parse_args()
    bundle = Path(sys.argv[0]).resolve()
    if bundle.suffix != ".pyz":
        parser.error("run the packaged NightHawkOS offline build .pyz")
    args.results.mkdir(parents=True, exist_ok=True)
    output = args.results.resolve() / f"nighthawk-build-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    output.mkdir()
    print("Build results:", output, flush=True)
    tools, reason = pinned_compiler()
    work_parent = str(output)
    if os.name == "nt":
        # The original vendor tar contains nested CMake object paths longer than MAX_PATH.
        if work_parent.startswith("\\\\"):
            work_parent = "\\\\?\\UNC\\" + work_parent[2:]
        else:
            work_parent = "\\\\?\\" + work_parent
    with TemporaryDirectory(prefix="nh-", dir=work_parent) as temp, ZipFile(bundle) as archive:
        root = output / Path(temp).name / "source"
        for item in archive.infolist():
            if item.filename.startswith("source/"):
                dest = Path(archive.extract(item, temp))
                dest.chmod(item.external_attr >> 16 & 0o777)
        if args.board_dtb:
            data = args.board_dtb.read_bytes()
            if len(data) < 40 or data[:4] != bytes.fromhex("d00dfeed") or not 40 <= int.from_bytes(data[4:8], "big") <= len(data):
                parser.error("--board-dtb must point to a flattened device tree")
            path = root / BOARD_DTB
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        report = json.loads(archive.read("provenance.json"))
        report.update(host=platform.platform(), toolchain=CHANNEL, results={})
        linker = args.linker or shutil.which("ld.lld")
        for arch in ARCHES:
            print(f"Checking {arch} ...", flush=True)
            row = verify_target(root, output, arch, tools, reason, linker)
            report["results"][arch] = row
            print(arch, row["kernel"], row.get("reason", ""), flush=True)
            (output / "build-result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if args.loongarch_qemu:
            print("Checking loongarch64 (qemu) ...", flush=True)
            row = verify_target(root, output, "loongarch64", tools, reason, None, loongarch_qemu=True)
            report["loongarch_qemu"] = row
            print("loongarch64-qemu", row["kernel"], row.get("reason", ""), flush=True)
            (output / "build-result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    rows = list(report["results"].values())
    if args.loongarch_qemu:
        rows.append(report["loongarch_qemu"])
    return 0 if all(r["kernel"] == "built" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
