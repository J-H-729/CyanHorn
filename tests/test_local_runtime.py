from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from osinsight.verification.report_evidence import behavior_example

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_runtime as runtime
from check_fixed_behavior import SOURCES, verified_functions


class RuntimeTests(unittest.TestCase):
    def test_local_dataset_and_explicit_directory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"
            data = root.parent / "CyanHorn-validation" / runtime.DATA
            data.mkdir(parents=True)
            (data / "version_manifest.json").write_text("{}")
            self.assertEqual(runtime.find_dataset(runtime.asset_dirs(root)), data)
            with self.assertRaises(ValueError):
                runtime.find_dataset(runtime.asset_dirs(root, root / "other"))

    def test_data_check_rejects_a_changed_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "version_manifest.json"
            data.write_bytes(b"{}")
            (root / "SHA256SUMS.txt").write_text(sha256(b"{}").hexdigest() + "  version_manifest.json")
            self.assertEqual(runtime.check_files(root), 1)
            with self.assertRaisesRegex(ValueError, "发布版"):
                runtime.check_files(root, pinned=True)
            data.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                runtime.check_files(root)

    def test_detect_local_model_without_replacing_explicit_choices(self):
        with patch.object(os, "environ", {}), patch.object(runtime, "ollama_models",
                                                           return_value=["other", runtime.PREFERRED_MODEL]):
            self.assertEqual(runtime.configure_model(), (True, runtime.PREFERRED_MODEL))
            self.assertEqual(os.environ["LLM_BASE_URL"], runtime.LOCAL + "/v1")
            os.environ["LLM_MODEL"] = "missing"
            self.assertFalse(runtime.configure_model()[0])
            self.assertEqual(os.environ["LLM_MODEL"], "missing")

    def test_never_probe_an_external_provider(self):
        with patch.object(os, "environ", {"LLM_BASE_URL": "https://example.invalid/v1"}), \
                patch.object(runtime, "ollama_models") as request:
            self.assertFalse(runtime.configure_model()[0])
            request.assert_not_called()

    def test_model_outage_keeps_index_mode(self):
        with patch.object(os, "environ", {}), patch.object(runtime, "ollama_models", side_effect=OSError):
            self.assertFalse(runtime.configure_model()[0])
            self.assertNotIn("LLM_MODEL", os.environ)

    def test_local_key_never_falls_through_to_default_provider(self):
        with patch.object(os, "environ", {"LLM_API_KEY": "ollama", "LLM_MODEL": "qwen"}), \
                patch.object(runtime, "ollama_models", side_effect=OSError):
            self.assertFalse(runtime.configure_model()[0])
            self.assertEqual(os.environ["LLM_BASE_URL"], runtime.LOCAL + "/v1")


class BehaviorTests(unittest.TestCase):
    def test_only_attach_to_matching_hashes_and_preserve_side_order(self):
        for name, expected in (("memmove", 6), ("memcmp", 2)):
            hashes = [source[2][name][2] for source in SOURCES]
            forward = behavior_example(name, hashes)
            reverse = behavior_example(name, hashes[::-1])
            self.assertEqual(forward["different"], expected)
            self.assertEqual([row["new"] for row in forward["cases"]],
                             [row["historical"] for row in reverse["cases"]])
            self.assertIsNone(behavior_example(name, [hashes[0], None]))
            self.assertIsNone(behavior_example(name, [hashes[0], hashes[0]]))
            self.assertIsNone(behavior_example("memcpy", hashes))

    def test_probe_refuses_modified_source_before_compilation(self):
        with patch("check_fixed_behavior.git_read", return_value=b"changed\n" * 60):
            with self.assertRaisesRegex(ValueError, "unknown definition"):
                verified_functions(Path("unused"), SOURCES[0], "a_")

    def test_only_line_endings_can_differ_from_the_measured_definition(self):
        def hashes(blobs):
            return [sha256(blob).hexdigest() for blob in blobs]

        one, two = b"x\ny", b"z\r\nq"
        from osinsight.verification.report_evidence import _measurements
        samples = {**_measurements(), "sources": [
            {"commit": "sample", "hashes": {"memcmp": digest}} for digest in hashes([one, two])
        ]}
        with patch("osinsight.verification.report_evidence._measurements", return_value=samples):
            blobs = [b"x\r\ny", b"z\nq"]
            self.assertTrue(behavior_example("memcmp", hashes(blobs), blobs)["line_endings_normalized"])
            changed = [b"x\r\nY", blobs[1]]
            self.assertIsNone(behavior_example("memcmp", hashes(changed), changed))
            self.assertIsNone(behavior_example("memcmp", hashes(changed), blobs))
