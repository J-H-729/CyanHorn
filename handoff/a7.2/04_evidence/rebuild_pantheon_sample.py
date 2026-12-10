"""Rebuild Pantheon's fixed s-c2 test for RISC-V Linux with the archived musl sysroot."""

import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


PANTHEON = "40e403a9834b89f3d92cab0e89eaf28c6dddabeb"
NPUCORE = "fd7310cecc9d472870e06e5874b7e2b4c9a344f5"
SUITE = "tests/24/ltp-full-20240524/testcases/open_posix_testsuite"
TOOLCHAIN = "riscv64-linux-musl-cross"


def git(repo, *args):
    # The empty pthread archive is eight bytes. Text conversion would corrupt its header.
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", "-C", str(repo), *args])


def rebuild(repos: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    pantheon = repos / "2024_pantheon.git"
    npucore = repos / "2022_npucore.git"
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        for name in ["s-c2.c", "testfrmw.c", "testfrmw.h"]:
            path = f"{SUITE}/stress/threads/pthread_mutex_lock/{name}"
            (work / name).write_bytes(git(pantheon, "cat-file", "blob", f"{PANTHEON}:{path}"))
        (work / "posixtest.h").write_bytes(git(pantheon, "cat-file", "blob", f"{PANTHEON}:{SUITE}/include/posixtest.h"))
        archive = git(
            npucore, "archive", "--format=zip", f"{NPUCORE}:{TOOLCHAIN}/riscv64-linux-musl",
            "include", "lib/crt1.o", "lib/crti.o", "lib/crtn.o", "lib/libc.a", "lib/libpthread.a",
        )
        with ZipFile(BytesIO(archive)) as files:
            files.extractall(work / "sysroot")
        gcc_archive = f"{TOOLCHAIN}/lib/gcc/riscv64-linux-musl/10.2.1/libgcc.a"
        (work / "libgcc.a").write_bytes(git(npucore, "cat-file", "blob", f"{NPUCORE}:{gcc_archive}"))

        env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
        commands = [
            ["clang", "--target=riscv64-linux-musl", "--sysroot=sysroot", "-isystem", "sysroot/include",
             "-march=rv64gc", "-mabi=lp64d", "-O0", "-g", "-gdwarf-4", "-fdebug-compilation-dir=.",
             "-mno-relax", "-c", "s-c2.c", "-o", "s-c2.o"],
            ["ld.lld", "-m", "elf64lriscv", "-static", "--no-relax", "--emit-relocs", "-Map=s-c2.map",
             "-o", "s-c2.elf", "sysroot/lib/crt1.o", "sysroot/lib/crti.o", "s-c2.o", "-Lsysroot/lib",
             "--start-group", "-lpthread", "-lc", "libgcc.a", "--end-group", "sysroot/lib/crtn.o"],
        ]
        for command in commands:
            if os.name == "nt":
                command[0] += ".exe"
            print(" ".join(command), flush=True)
            subprocess.run(command, cwd=work, env=env, check=True)

        result = work / "result"
        result.mkdir()
        for name in ["s-c2.elf", "s-c2.map"]:
            path = work / name
            print(f"{sha256(path.read_bytes()).hexdigest()}  {name}")
            path.rename(result / name)
        result.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical-source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rebuild(args.historical_source_root.resolve(), args.output.resolve())
