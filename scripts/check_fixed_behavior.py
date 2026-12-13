"""Reproduce host-side results for four pinned C definitions. Never build an upload."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from index_c_project import git_read


SOURCES = (
    ("fa2ddcb7ca87a77af579380a6eafd5aff163b44f", "kernel/string.c", {
        "memcmp": (14, 28, "f52e3de52b8177d7a63266b8bd71cde5ca17337008be8742e612c24ab8392ba9"),
        "memmove": (30, 51, "7951ff3e77b5860c9121406323b029a009c01b8c281a76a8eb13a9e5cb3bef11"),
    }),
    ("8ffb4015950058f318d91c327789c05fb51fe02f", "libs/string.c", {
        "memcmp": (19, 27, "0950f2c8d6277cedfb7ed266649831ef06a67284f84e18909b1a3f918aa38c54"),
        "memmove": (29, 39, "b08d470fc14b6d81b69c0bac2a608e5cea3a80d965235f10d4f02fb680544238"),
    }),
)

# Compare return values and full buffers, including the bytes outside the requested range.
COMPARE = (("4142", "4143", 0), ("4142", "4142", 2), ("4142", "4143", 2),
           ("4143", "4142", 2), ("80", "00", 1), ("00", "FF", 1))
MOVES = ((0, 4, 2), (0, 1, 4), (1, 0, 4), (1, 1, 3))
FLAGS = ["-std=c11", "-O0", "-fno-builtin"]
RECORD = Path(__file__).resolve().parents[1] / "src/osinsight/verification/fixed_behavior.json"


def verified_functions(repo, source, prefix):
    commit, path, entries = source
    lines = git_read(repo, "show", f"{commit}:{path}").split(b"\n")
    fragments = []
    for name, (first, last, expected) in entries.items():
        raw = b"\n".join(lines[first-1:last]).removesuffix(b"\r")
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Refusing to compile an unknown definition: {path} {name}")
        fragments.append(raw.decode("ascii").replace(name + "(", prefix + name + "(", 1))
    return "\n".join(fragments)


def harness(first, second):
    parts = [
        "#include <stdio.h>\n#include <stdint.h>\ntypedef unsigned int uint;\ntypedef unsigned char uchar;",
        first, second, "int main(void) {",
    ]
    for a, b, n in COMPARE:
        left, right = (",".join(map(str, bytes.fromhex(value))) for value in (a, b))
        parts.append(f'{{ uint8_t a[] = {{{left}}}, b[] = {{{right}}}; '
                     f'printf("%d %d\\n", a_memcmp(a,b,{n}), b_memcmp(a,b,{n})); }}')
    for src, dst, n in MOVES:
        for prefix in ("a", "b"):
            parts.append(f'{{ uint8_t v[] = "ABCDEF"; {prefix}_memmove(v+{dst},v+{src},{n}); '
                         'printf("%.6s\\n", (char *)v); }')
    return "\n".join(parts + ["return 0; }"])


def measure(compiler, xv6, oskernel):
    source = harness(verified_functions(xv6, SOURCES[0], "a_"), verified_functions(oskernel, SOURCES[1], "b_"))
    rows = {"memcmp": [], "memmove": []}
    with TemporaryDirectory(prefix="cyanhorn-test-") as tmp:
        binary = Path(tmp) / "check.exe"
        for mode in ("signed", "unsigned"):
            subprocess.run([compiler, *FLAGS, f"-f{mode}-char", "-x", "c", "-", "-o", str(binary)],
                           input=source.encode("ascii"), cwd=tmp, check=True, timeout=30)
            output = subprocess.check_output([str(binary)], cwd=tmp, timeout=5, text=True).splitlines()
            if len(output) != len(COMPARE) + 2 * len(MOVES):
                raise ValueError("Unexpected behavior harness output")
            for a, b, n in COMPARE:
                x, y = map(int, output.pop(0).split())
                rows["memcmp"].append(dict(mode=mode, case=f"{a} 与 {b}，比较 {n} 字节", values=[x, y]))
            for src, dst, n in MOVES:
                case = f"ABCDEF，偏移 {src} → {dst}，复制 {n} 字节"
                rows["memmove"].append(dict(mode=mode, case=case, values=[output.pop(0), output.pop(0)]))
    return {
        "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        "target": subprocess.check_output([compiler, "-dumpmachine"], text=True).strip(),
        "flags": FLAGS,
        "sources": [{"commit": commit, "file": path, "hashes": {k: entry[2] for k, entry in entries.items()}}
                    for commit, path, entries in SOURCES],
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xv6-repo", required=True, type=Path)
    parser.add_argument("--oskernel-repo", required=True, type=Path)
    parser.add_argument("--cc", default=shutil.which("gcc") or shutil.which("clang"))
    parser.add_argument("--output", type=Path, help="Save a new result file. Default: verify the bundled cases.")
    args = parser.parse_args()
    if not args.cc:
        parser.error("Specify GCC or Clang with --cc.")
    result = measure(shutil.which(args.cc) or str(Path(args.cc).resolve()), args.xv6_repo, args.oskernel_repo)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    else:
        expected = json.loads(RECORD.read_bytes())
        if any(result[k] != expected[k] for k in ("sources", "cases", "flags")):
            parser.error("Measurements differ from the bundled cases. Inspect a new --output file.")
    print(result["compiler"], result["target"])
    for name, rows in result["cases"].items():
        print(name, len(rows), "cases,", sum(x["values"][0] != x["values"][1] for x in rows), "different")


if __name__ == "__main__":
    main()
