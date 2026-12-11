import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from osinsight.data.recovery_evidence import dependency_evidence

EVIDENCE = Path(__file__).resolve().parents[1] / "handoff/a7.2/04_evidence"
sys.path.insert(0, str(EVIDENCE))
from nighthawk_candidate import compare_candidate


class NighthawkRecoveryTests(unittest.TestCase):
    def test_commit_history_and_alternative_libs(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            repo = Path(tmp)

            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=Test", "-c",
                                                "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args]).decode().strip()

            git("init", "-q")
            paths = ("kernel", "user", "Cargo.lock", "Cargo.toml", ".cargo/config.toml", "rust-toolchain.toml")
            for name in paths:
                path = repo / (name + "/Cargo.toml" if name in ("kernel", "user") else name)
                path.parent.mkdir(exist_ok=True)
                path.write_text('[workspace.package]\nversion = "0.1.0"\n')
            git("add", ".")
            git("commit", "-qm", "snapshot")
            manifest = {"version_anchors": {name: git("rev-parse", "HEAD:" + name) for name in paths},
                        "packages": [{"name": "osfs", "version": "0.1.0", "declared_paths": ["lib/osfs"],
                                      "status": "missing_local"}]}
            baseline = git("rev-parse", "HEAD")
            manifest["commit"] = baseline
            (repo / "lib/osfs/src").mkdir(parents=True)
            (repo / "lib/osfs/Cargo.toml").write_text('[package]\nname = "osfs"\nversion.workspace = true\n')
            (repo / "lib/osfs/src/lib.rs").write_text("pub fn init() {}\n")
            git("add", "lib")
            git("commit", "-qm", "candidate")
            candidate = git("rev-parse", "HEAD")
            (repo / "lib/osfs/src/lib.rs").write_text("pub fn init() { }\n")
            git("commit", "-qam", "alternative")
            (repo / "Cargo.lock").write_text("different\n")
            git("commit", "-qam", "different lock")
            report = compare_candidate(repo, None, manifest)
            self.assertEqual(report["commits_checked"], 4)
            self.assertFalse(report["baseline_only"])
            self.assertEqual(len(report["exact_match_lib_trees"]), 2)
            self_check = compare_candidate(repo, baseline, manifest)
            self.assertIsNone(self_check["best_with_lib"])
            self.assertTrue(self_check["baseline_only"])
            self.assertEqual(compare_candidate(repo, "HEAD", manifest)["best_anchor_count"], 5)
            row, = compare_candidate(repo, candidate, manifest)["candidates"]
            package, = row["local_packages"]
            self.assertTrue(package["declared_path_matches"] and package["version_matches"] and package["library_source_blob"])
            self.assertEqual(manifest["packages"][0]["status"], "missing_local")

    def test_recovery_summary_only_for_exact_snapshot(self):
        record = json.loads((EVIDENCE / "nighthawk_dependency_recovery.json").read_bytes())
        project, commit = record["project"], record["commit"]
        self.assertIsNone(dependency_evidence(project, "old"))
        self.assertIsNone(dependency_evidence("other", commit))
        result = dependency_evidence(project, commit)
        self.assertIn("58 个包已恢复", result["facts"][0])
        self.assertEqual(len(result["missing_local_packages"]), 22)
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp) / "recovery.json"
            record["candidate_check"] = {"commits_checked": 1, "anchor_count": 6,
                                         "best_anchor_count": 6, "exact_match_lib_trees": []}
            path.write_text(json.dumps(record), encoding="utf-8")
            self.assertIn("0 种 lib", dependency_evidence(project, commit, path)["facts"][-1])
            path.write_text('{"project":"2025_nighthawkos","commit":"old"}')
            with self.assertRaises(ValueError):
                dependency_evidence(project, "old", path)
