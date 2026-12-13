"""Boot the two reviewed NightHawkOS candidate kernels and record guest serial evidence."""

import argparse
from datetime import datetime
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4


COMMIT = "db76d0767aaf6697364aab7508b4593bce2b345b"
CANDIDATE = "3b2a7397cc6bab07b08c9be8cab6675fb61d7709"
PROFILES = (
    ("riscv64", "kernel-rv", "riscv64gc-unknown-none-elf", "default"),
    ("loongarch64", "kernel-la-qemu", "loongarch64-unknown-none", "qemu"),
)
MARKERS = (
    ("kernel_entry", b"try to init heap"),
    ("memory", b"memory init"),
    ("devices", b"[PROBE_DEV_TREE] INIT SUCCESS"),
    ("filesystem", b"[FILE_SYSTEM] INIT SUCCESS"),
    ("user_app_init", b"[USER_APP] INIT SUCCESS"),
    ("starting_shell", b"Begin to run shell.."),
    ("user_prompt", b"please input app name:"),
)


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_disk(path):
    with path.open("rb") as stream:
        stream.seek(1024)
        sb = stream.read(1024)
    if len(sb) != 1024 or sb[56:58] != b"\x53\xef":
        raise ValueError(f"{path}: expected a raw ext filesystem at offset zero")
    block_shift = struct.unpack_from("<I", sb, 24)[0]
    blocks = struct.unpack_from("<I", sb, 4)[0]
    length = path.stat().st_size
    if not blocks or block_shift > 6 or (blocks * 1024 << block_shift) > length:
        raise ValueError(f"{path}: invalid or truncated filesystem geometry")
    return {"file": path.name, "bytes": length, "block_size": 1024 << block_shift, "sha256": checksum(path)}


def classify(serial):
    # Compare complete guest output lines. Firmware or host messages do not demonstrate a kernel boot.
    lines = [line.strip() for line in serial.splitlines()]
    stages = [name for name, marker in MARKERS if marker in lines]
    # usershell() prints its guide and then getcwd's 64-byte buffer followed by ':'.
    guide = b"NighthawkOS Quick Command Guide:"
    if "user_prompt" not in stages and guide in lines:
        for line in lines[lines.index(guide) + 1:]:
            if line.startswith(b"/") and line.endswith(b":") and len(line) == 65:
                path, _, padding = line[:-1].partition(b"\x00")
                if path.startswith(b"/") and not padding.strip(b"\x00"):
                    stages.append("user_prompt")
                    break
    if any(b"PanicInfo {" in line or b"panicked at" in line for line in lines):
        return "guest_panic", stages
    if "user_prompt" in stages and "filesystem" in stages:
        return "user_prompt", stages
    return ("partial_boot" if stages else "no_kernel_marker"), stages


def run_profile(arch, kernel, disk, executable, output, timeout):
    bus = "device" if arch == "riscv64" else "pci"
    serial = output / f"{arch}.serial.log"
    stderr = output / f"{arch}.qemu.log"
    serial_path = str(serial).replace(",", ",,")
    args = [executable, "-machine", "virt", "-m", "1G", "-smp", "1", "-display", "none",
            "-monitor", "none", "-chardev", f"file,id=uart,path={serial_path}", "-serial", "chardev:uart",
            "-no-reboot", "-kernel", str(kernel)]
    if arch == "riscv64":
        args += ["-bios", "default"]
    # Keep all guest disk writes in QEMU's temporary snapshot and give the guest a local-only NIC.
    drive_path = str(disk).replace(",", ",,")
    args += ["-drive", f"file={drive_path},format=raw,if=none,id=x0,snapshot=on",
             "-device", f"virtio-blk-{bus},drive=x0", "-netdev", "hubport,id=n0,hubid=0",
             "-device", f"virtio-net-{bus},netdev=n0", "-rtc", "base=utc"]
    row = {"command": args, "serial_log": serial.name, "qemu_log": stderr.name}
    serial.touch()
    try:
        version = subprocess.run([executable, "--version"], capture_output=True, check=True, timeout=10)
        row["qemu_version"] = version.stdout.decode(errors="replace").splitlines()[0]
        with TemporaryDirectory(prefix=f"{arch}-tmp-", dir=output) as temp, stderr.open("wb") as host:
            env = {**os.environ, "TMPDIR": temp, "TMP": temp, "TEMP": temp}
            try:
                process = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=host, stderr=host,
                                         timeout=timeout, env=env)
                row["exit_code"] = process.returncode
            except subprocess.TimeoutExpired:
                row["timeout_seconds"] = timeout
    except (OSError, subprocess.SubprocessError, IndexError) as error:
        return {**row, "status": "qemu_error", "reason": str(error)}
    status, stages = classify(serial.read_bytes())
    if row.get("exit_code", 0) != 0 and status != "guest_panic":
        status = "qemu_error"
        row["reason"] = stderr.read_text(encoding="utf-8", errors="replace")[-1000:].strip()
    row.update(status=status, observed=stages)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--disk", type=Path, help="Raw ext filesystem image (default: minimal-ext4.img in the kit).")
    parser.add_argument("--qemu-dir", type=Path, help="Directory containing both qemu-system executables.")
    parser.add_argument("--results", type=Path, help="Parent of the new report folder (default: build directory).")
    parser.add_argument("--timeout", type=int, default=60, help="Maximum boot observation time per architecture.")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    root = args.build_dir.resolve()
    disk = (args.disk or root / "minimal-ext4.img").resolve()
    build = json.loads((root / "build-result.json").read_bytes())
    if (build["competition_commit"], build["candidate_commit"]) != (COMMIT, CANDIDATE):
        parser.error("build-result.json belongs to another snapshot or candidate")
    report = {"competition_commit": COMMIT, "candidate_commit": CANDIDATE,
              "disk": check_disk(disk), "profiles": {}}
    parent = (args.results or root).resolve()
    output = parent / f"nighthawk-boot-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    output.mkdir(parents=True)
    print("Boot report:", output, flush=True)
    if args.qemu_dir and os.name == "nt":
        # MSYS2 DLLs and helper tools live beside the system emulators.
        os.environ["PATH"] = str(args.qemu_dir.resolve()) + os.pathsep + os.environ.get("PATH", "")
    for arch, name, triple, features in PROFILES:
        record = build["results"]["riscv64"] if arch == "riscv64" else build["loongarch_qemu"]
        kernel = root / name
        digest = checksum(kernel)
        if (record["kernel"], record["artifact"], record["target"], record["kernel_features"],
                record["elf"]["sha256"]) != ("built", name, triple, features, digest):
            parser.error(f"{name}: kernel or build record mismatch")
        program = f"qemu-system-{arch}"
        exe = shutil.which(str(args.qemu_dir.resolve() / program) if args.qemu_dir else program)
        if exe:
            row = run_profile(arch, kernel, disk, exe, output, args.timeout)
        else:
            row = {"status": "missing_qemu", "reason": f"{program} not found"}
        report["profiles"][arch] = {**row, "kernel": name, "kernel_sha256": digest, "features": features}
        (output / "boot-result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(arch, row["status"], row.get("reason") or ", ".join(row.get("observed", [])), flush=True)
    return 0 if all(row["status"] == "user_prompt" for row in report["profiles"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
