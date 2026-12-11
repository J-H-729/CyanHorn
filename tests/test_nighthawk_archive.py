from collections import defaultdict
from hashlib import sha1, sha256
import json
from io import BytesIO
from pathlib import Path
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "handoff/a7.2/04_evidence"))
from nighthawk_archive import inspect_archive


class ArchiveRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "vendor").mkdir()
        self.zip = self.root / "source.zip"
        self.base = {"Cargo.toml": b'[workspace]\nmembers=["lib/osfs"]', "Cargo.lock": b"version=4\n",
                     ".cargo/config.toml": b"[net]\noffline=true", "rust-toolchain.toml": b'[toolchain]\nchannel="nightly"',
                     "kernel/src/lib.rs": b"fn boot() {}", "user/src/lib.rs": b"fn start() {}"}
        self.expected = {p: (sha1(f"blob {len(data)}\0".encode()+data).hexdigest(),
                             "100755" if p.startswith("kernel/") else "100644") for p, data in self.base.items()}
        anchors = {p: self.expected[p][0] for p in self.base if p in ("Cargo.toml", "Cargo.lock", ".cargo/config.toml", "rust-toolchain.toml")}
        anchors.update(kernel="kernel-tree", user="user-tree")
        self.manifest = {"version_anchors": anchors, "packages": [{"name": "osfs", "version": "0.1.0",
                         "status": "missing_local", "declared_paths": ["lib/osfs"]}]}
        self.local = {"lib/osfs/Cargo.toml": b'[package]\nname="osfs"\nversion="0.1.0"',
                      "lib/osfs/src/lib.rs": b"pub fn init() {}", "lib/shared.txt": b"shared"}
        self.registry, self.recovered, self.rejected = {}, {}, defaultdict(list)

    def check(self, files, *, wrap=True, windows=False, clear_exec=False):
        with ZipFile(self.zip, "w") as archive:
            for p, data in files.items():
                info = ZipInfo(("OS-main/" if wrap else "") + p)
                info.create_system = 0 if windows else 3
                perm = 0o755 if p.startswith("kernel/") and not clear_exec else 0o644
                info.external_attr = 32 if windows else (stat.S_IFREG | perm) << 16
                archive.writestr(info, data)
        return inspect_archive(self.zip, self.expected, self.manifest, self.root,
                               registry=self.registry, recovered=self.recovered, rejected=self.rejected)

    def test_wrapped_zip_keeps_candidate_separate_and_hashes_entire_tree(self):
        result = self.check({**self.base, **self.local})
        self.assertEqual(result["prefix"], "OS-main/")
        self.assertTrue(all(item["object_matches"] for item in result["anchors"].values()))
        self.assertEqual(result["matching_local_names"], ["osfs"])
        attachment = self.root / result["candidate_lib"]["file"]
        self.assertEqual(sha256(attachment.read_bytes()).hexdigest(), result["candidate_lib"]["sha256"])
        with ZipFile(attachment) as archive:
            self.assertEqual({p:archive.read(p) for p in archive.namelist()}, self.local)
        self.assertEqual(self.manifest["packages"][0]["status"], "missing_local")

    def test_missing_modes_and_modified_files_have_separate_evidence(self):
        data = {**self.base, **self.local, "user/src/lib.rs": b"changed"}
        result = self.check(data, windows=True, wrap=False)
        self.assertTrue(result["anchors"]["kernel"]["content_matches"])
        self.assertFalse(result["anchors"]["kernel"]["object_matches"])
        self.assertEqual(result["anchors"]["kernel"]["unknown_modes"], 1)
        self.assertEqual(result["anchors"]["user"]["changed"], ["user/src/lib.rs"])
        self.assertNotIn("candidate_lib", result)
        result = self.check({**self.base, **self.local}, clear_exec=True)
        self.assertEqual(result["anchors"]["kernel"]["mode_differences"], ["kernel/src/lib.rs"])
        self.assertNotIn("candidate_lib", result)

    def test_vendor_claims_stay_candidates_and_changed_files_are_rejected(self):
        pkg = {"name":"example", "version":"0.2.0", "checksum":"c"*64}
        self.registry[pkg["checksum"]] = pkg
        members = {"Cargo.toml": b'[package]\nname="example"\nversion="0.2.0"', "src/lib.rs": b"pub fn sample() {}"}
        checksum = {"package":pkg["checksum"], "files":{p:sha256(data).hexdigest() for p, data in members.items()}}
        files = {**self.base, **{"vendor/example/"+p:data for p,data in members.items()},
                 "vendor/example/.cargo-checksum.json": json.dumps(checksum).encode()}
        self.check({**files, "vendor/example/src/lib.rs": b"edited"})
        self.assertFalse(self.recovered)
        self.assertEqual(self.rejected[pkg["checksum"]][0]["reason"], "file_list_or_contents_differ")
        self.check({**files, "vendor/example/extra.txt": b"extra"})
        self.assertEqual(self.rejected[pkg["checksum"]][-1]["reason"], "file_inventory_differs")
        candidate, = self.check(files)["vendor_candidates"]
        self.assertEqual(candidate["name"], "example")
        self.assertFalse(self.recovered)
        self.assertEqual((self.root/"candidate-vendor/example-0.2.0/src/lib.rs").read_bytes(), members["src/lib.rs"])

    def test_only_matching_original_crate_bytes_count_as_restored(self):
        metadata = b'[package]\nname="example"\nversion="0.2.0"\n'
        stream = BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            info = tarfile.TarInfo("example-0.2.0/Cargo.toml")
            info.size = len(metadata)
            archive.addfile(info, BytesIO(metadata))
        data = stream.getvalue()
        checksum = sha256(data).hexdigest()
        self.registry[checksum] = {"name":"example", "version":"0.2.0", "checksum":checksum}
        name = "cache/example-0.2.0.crate"
        self.check({**self.base, name: data + b"changed"})
        self.assertFalse(self.recovered)
        self.assertEqual(self.rejected[checksum][0]["reason"], "archive_checksum_mismatch")
        check = self.check({**self.base, name: data})
        self.assertEqual(self.recovered[checksum]["archive_sha256"], check["sha256"])
        self.assertEqual((self.root/"vendor/example-0.2.0/Cargo.toml").read_bytes(), metadata)

    def test_incomplete_source_and_ambiguous_paths_are_rejected(self):
        result = self.check({**self.base, "kernel/extra.c": b"extra"})
        self.assertEqual(result["anchors"]["kernel"]["extra"], ["kernel/extra.c"])
        with self.assertRaises(ValueError):
            self.check({**self.base, "../outside": b"x"})
        with self.assertRaises(ValueError):
            self.check({**self.base, "User/src/main.rs": b"x"})
        with self.assertRaises(ValueError):
            self.check({"kernel/src/main.rs": b"x"})
