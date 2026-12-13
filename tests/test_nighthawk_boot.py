from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "handoff/a7.2/04_evidence"))
from verify_nighthawk_boot import classify, run_profile


class NightHawkBootTests(unittest.TestCase):
    def test_firmware_kernel_and_userspace_are_distinct(self):
        self.assertEqual(classify(b"OpenSBI v1.7\nBoot HART ID: 0")[0], "no_kernel_marker")
        partial = b"try to init heap\r\nBegin to run shell..\r\n"
        self.assertEqual(classify(partial), ("partial_boot", ["kernel_entry", "starting_shell"]))
        output = partial + b"[FILE_SYSTEM] INIT SUCCESS\r\nplease input app name:\r\n"
        self.assertEqual(classify(output)[0], "user_prompt")
        self.assertEqual(classify(output + b'PanicInfo { message: ... }')[0], "guest_panic")

    def test_usershell_guide_requires_the_following_path_prompt(self):
        fs = b"[FILE_SYSTEM] INIT SUCCESS\r\n"
        guide = b"NighthawkOS Quick Command Guide:\r\n"
        prompt = b"/".ljust(64, b"\0") + b":"
        self.assertEqual(classify(fs + guide + prompt)[0], "user_prompt")
        self.assertEqual(classify(fs + guide)[0], "partial_boot")
        self.assertEqual(classify(fs + prompt + b"\n" + guide)[0], "partial_boot")

    def test_timeout_preserves_guest_evidence_and_host_output_is_separate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)

            def emulate(args, **kwargs):
                if "--version" in args:
                    return subprocess.CompletedProcess(args, 0, b"QEMU emulator version test\n")
                self.assertIn("virtio-blk-pci,drive=x0", args)
                self.assertIn("snapshot=on", args[args.index("-drive") + 1])
                scratch = Path(kwargs["env"]["TMPDIR"])
                self.assertEqual(scratch.parent, root)
                self.assertTrue(scratch.is_dir())
                self.assertEqual({kwargs["env"][name] for name in ("TMP", "TEMP")}, {str(scratch)})
                (scratch / "vl.test").touch()
                (root / "loongarch64.serial.log").write_bytes(b"try to init heap\n")
                kwargs["stderr"].write(b"[FILE_SYSTEM] INIT SUCCESS\nplease input app name:\n")
                raise subprocess.TimeoutExpired(args, 1)

            with patch("verify_nighthawk_boot.subprocess.run", side_effect=emulate):
                row = run_profile("loongarch64", root / "kernel-la-qemu", root / "disk.img",
                                  "qemu-system-loongarch64", root, 1)
            self.assertEqual((row["status"], row["observed"]), ("partial_boot", ["kernel_entry"]))
            self.assertEqual(row["timeout_seconds"], 1)
            self.assertFalse(list(root.glob("loongarch64-tmp-*")))
