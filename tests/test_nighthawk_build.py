from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "handoff/a7.2/04_evidence"))
from verify_nighthawk_build import cargo_error, elf_evidence, verify_target


class CandidateBuildTests(unittest.TestCase):
    def test_kernel_requires_matching_architecture_and_executable_entry(self):
        data = bytearray(128)
        data[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HHIQQ", data, 16, 2, 243, 1, 0x80000000, 64)
        struct.pack_into("<HHH", data, 52, 64, 56, 1)
        struct.pack_into("<IIQQQQQQ", data, 64, 1, 5, 0, 0x80000000, 0x80000000, 128, 128, 4096)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "kernel"
            path.write_bytes(data)
            self.assertEqual(elf_evidence(path, 243, 2)["entry"], "0x80000000")
            with self.assertRaises(ValueError):
                elf_evidence(path, 258, 2)
            with self.assertRaises(ValueError):
                elf_evidence(path, 243, 1)
            struct.pack_into("<I", data, 68, 4)
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                elf_evidence(path, 243, 2)

    def test_missing_compiler_records_board_input_separately(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rv = verify_target(root, root, "riscv64", None, "missing compiler", None)
            la = verify_target(root, root, "loongarch64", None, "missing compiler", None)
            self.assertEqual(rv["kernel"], "blocked_toolchain")
            self.assertNotIn("board_dtb_sha256", rv)
            self.assertEqual(la["kernel"], "blocked_toolchain")
            self.assertIsNone(la["board_dtb_sha256"])
            self.assertNotIn("elf", la)

    def test_msvc_host_profile_and_qemu_kernel_flags(self):
        def fail_kernel(args, cwd, env, log):
            self.assertEqual(env["CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_OPT_LEVEL"], "2")
            self.assertIn("--frozen", args)
            if cwd.name == "user":
                self.assertNotIn("--no-default-features", args)
            else:
                self.assertEqual(args[-3:], ["--no-default-features", "--features", "qemu"])
                print("error: missing kernel input", file=log, flush=True)
                raise subprocess.CalledProcessError(101, args)

        with TemporaryDirectory() as tmp, patch("verify_nighthawk_build.subprocess.check_output",
                return_value=b"rustc 1.86.0-nightly\nhost: x86_64-pc-windows-msvc\n"), patch(
                "verify_nighthawk_build.command", side_effect=fail_kernel) as run:
            root = Path(tmp)
            row = verify_target(root, root, "loongarch64", {"cargo": "cargo", "rustc": "rustc"},
                                None, None, loongarch_qemu=True)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(row["kernel_features"], "qemu")
            self.assertEqual(row["user"], "built")
            self.assertEqual(row["kernel"], "failed")
            self.assertEqual(row["reason"], "error: missing kernel input")
            self.assertTrue((root / "loongarch64-qemu.log").is_file())
            self.assertNotIn("board_dtb_sha256", row)

    def test_host_link_error_keeps_first_missing_symbol(self):
        with TemporaryDirectory() as tmp:
            log = Path(tmp) / "riscv64.log"
            log.write_text('error: linking with linker failed\n'
                           'config.obj : error LNK2019: unresolved external symbol _skernel\n'
                           'error: could not compile kernel\n', encoding="utf-8")
            self.assertIn("LNK2019: unresolved external symbol _skernel", cargo_error(log, "exit 101"))
