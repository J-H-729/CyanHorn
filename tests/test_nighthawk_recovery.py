import json
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from osinsight.data.recovery_evidence import dependency_evidence

EVIDENCE = Path(__file__).resolve().parents[1] / "handoff/a7.2/04_evidence"
sys.path.insert(0, str(EVIDENCE))
from nighthawk_candidate import compare_candidate
import recover_nighthawk_vendor as recovery
from recover_nighthawk_vendor import blobs, collect_git_candidates, git, tree
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nighthawk_git_sources as git_sources


class NighthawkRecoveryTests(unittest.TestCase):
    def test_locked_git_report_with_partial_results_and_offline_reuse(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            git(source, "init", "-q")

            def commit(message):
                git(source, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", message)
                return git(source, "rev-parse", "HEAD").decode().strip()

            (source / "Cargo.toml").write_bytes(b'[package]\nname="example"\nversion="1.0.0"\n')
            git(source, "add", "Cargo.toml")
            sub = commit("first version")
            git(source, "update-index", "--add", "--cacheinfo", f"160000,{sub},nested")
            pin = commit("locked revision")
            locked_tree = git(source, "rev-parse", pin + "^{tree}").decode().strip()
            rows, lock = [], b""
            for name, oid in [("example", pin), ("missing", "a"*40)]:
                url = f"git+https://github.com/team/{name}?branch=main#{oid}"
                rows.append(dict(name=name, version="1.0.0", source=url, git_commit=oid,
                                 status="pinned_git_source_needed", local_git_objects=[]))
                lock += f'[[package]]\nname="{name}"\nversion="1.0.0"\nsource="{url}"\n'.encode()
            (source / "Cargo.lock").write_bytes(lock)
            git(source, "add", "Cargo.lock")
            snapshot = commit("later competition snapshot")
            lock = git(source, "show", snapshot + ":Cargo.lock")
            base = root / "recovery.json"
            out = root / "recovery-with-git.json"
            base.write_text(json.dumps(dict(project="demo", commit=snapshot, packages=rows,
                                            lock_sha256=sha256(lock).hexdigest())), encoding="utf-8")
            verify = git_sources.verify_source
            with patch.object(git_sources, "verify_source", side_effect=lambda d, url, p: verify(d, source.as_uri(), p)):
                git_sources.check_locked_sources(source, base, out, "demo", snapshot)
            record = json.loads(out.read_bytes())
            self.assertEqual(record["base_manifest_sha256"], sha256(base.read_bytes()).hexdigest())
            ok, missing = record["packages"]
            self.assertEqual(ok["git_check"]["tree"], locked_tree)
            self.assertEqual(ok["git_check"]["submodules"], [{"path": "nested", "commit": sub}])
            self.assertEqual(ok["status"], "pinned_git_commit_verified")
            self.assertFalse(missing["git_check"]["verified"])
            self.assertTrue(any("1/2" in f for f in dependency_evidence("demo", snapshot, out)["facts"]))
            cached = root / ok["git_check"]["repository"]
            self.assertEqual(verify(cached, (root/"offline").as_uri(), pin)["tree"], locked_tree)
            original = json.loads(base.read_bytes())
            self.assertNotIn("git_check", original["packages"][0])
            original["packages"][0]["source"] = original["packages"][1]["source"]
            base.write_text(json.dumps(original), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Git 依赖"):
                git_sources.check_locked_sources(source, base, out, "demo", snapshot)

    def test_interrupted_fetch_resumes_with_only_the_missing_archives(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            repo = root / "repos/2025_nighthawkos.git"
            repo.mkdir(parents=True)
            git(repo, "init", "-q")
            archives, lock_rows = {}, []
            for name in ("first", "second"):
                manifest = f'[package]\nname="{name}"\nversion="1.0.0"\n'.encode()
                stream = BytesIO()
                with tarfile.open(fileobj=stream, mode="w:gz") as crate:
                    info = tarfile.TarInfo(f"{name}-1.0.0/Cargo.toml")
                    info.size = len(manifest)
                    crate.addfile(info, BytesIO(manifest))
                archives[name] = stream.getvalue()
                lock_rows.append(f'[[package]]\nname="{name}"\nversion="1.0.0"\nsource="{recovery.REGISTRY}"\n'
                                 f'checksum="{sha256(archives[name]).hexdigest()}"\n')
            (repo / "Cargo.lock").write_text("\n".join(lock_rows), encoding="utf-8")
            for path in ("kernel/Cargo.toml", "user/Cargo.toml", "Cargo.toml", ".cargo/config.toml", "rust-toolchain.toml"):
                file = repo / path
                file.parent.mkdir(exist_ok=True)
                file.write_bytes(b"# test fixture\n")
            git(repo, "add", ".")
            git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c",
                "commit.gpgsign=false", "commit", "-qm", "snapshot")
            commit = git(repo, "rev-parse", "HEAD").decode().strip()
            cache, out = root / "cache", root / "output"
            args = ["recover", "--repos", str(repo.parent), "--crate-cache", str(cache), "--output", str(out)]
            with patch.object(recovery, "SNAPSHOT", commit), patch.object(recovery, "urlopen") as download:
                with patch.object(sys, "argv", args):
                    recovery.main()
                download.assert_not_called()
                self.assertEqual(json.loads((out / "recovery.json").read_bytes())["counts"], {"missing_registry": 2})
                out = root / "online"
                args[-1] = str(out)
                with patch.object(sys, "argv", args + ["--fetch-missing"]):
                    download.side_effect = [BytesIO(archives["first"]), BytesIO(b"truncated transfer")]
                    with patch.object(sys, "stderr", new_callable=StringIO) as errors, self.assertRaises(SystemExit) as failure:
                        recovery.main()
                    self.assertEqual(failure.exception.code, 1)
                    self.assertIn("expected SHA-256", errors.getvalue())
                    self.assertFalse(out.exists())
                    self.assertEqual([p.name for p in cache.iterdir()], ["first-1.0.0.crate"])
                    download.reset_mock()
                    download.side_effect = [BytesIO(archives["second"])]
                    recovery.main()
                    download.assert_called_once_with("https://static.crates.io/crates/second/second-1.0.0.crate", timeout=30)
            record = json.loads((out / "recovery.json").read_bytes())
            self.assertEqual(record["counts"], {"restored": 2})
            for row in record["packages"]:
                package = out / "vendor" / f"{row['name']}-1.0.0"
                checks = json.loads((package / ".cargo-checksum.json").read_bytes())
                self.assertEqual(checks["package"], row["checksum"])
                self.assertEqual(checks["files"]["Cargo.toml"], sha256((package / "Cargo.toml").read_bytes()).hexdigest())

    def test_donor_versions_are_packaged_with_their_own_provenance(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            repo = root / "donor"
            repo.mkdir()
            git(repo, "init", "-q")
            crate = repo / "vendor/example"
            crate.mkdir(parents=True)
            (crate / "Cargo.toml").write_bytes(b'[package]\nname="example"\nversion="0.4.0"\n')
            (crate / "src").mkdir()
            (crate / "src/lib.rs").write_bytes(b"pub fn execute() {}\n")
            (repo / "Cargo.lock").write_bytes(b'[[package]]\nname="example"\nversion="0.4.0"\nsource="registry+other"\n')
            git(repo, "add", ".")
            git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c",
                "commit.gpgsign=false", "commit", "-qm", "donor")
            commit = git(repo, "rev-parse", "HEAD").decode().strip()
            with blobs(repo) as read:
                rows = collect_git_candidates(repo, commit, tree(repo, commit), read,
                                              {("example", "0.4.0"), ("other", "0.4.0")}, root)
            self.assertEqual(list(rows), [("example", "0.4.0")])
            item, = rows[("example", "0.4.0")]
            self.assertEqual(item["tree"], git(repo, "rev-parse", "HEAD:vendor/example").decode().strip())
            self.assertEqual(item["donor_lock_records"][0]["source"], "registry+other")
            bundle = root / item["attachment"]
            self.assertEqual(sha256(bundle.read_bytes()).hexdigest(), item["sha256"])
            with ZipFile(bundle) as archive:
                self.assertEqual(set(archive.namelist()), {"Cargo.toml", "src/lib.rs"})
                self.assertEqual(archive.read("src/lib.rs"), git(repo, "show", "HEAD:vendor/example/src/lib.rs"))
            self.assertFalse((root / "vendor").exists())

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
        self.assertTrue(any("21 个包的完整 Git 目录对象相同" in fact for fact in result["facts"]))
        self.assertTrue(any("可重定位 ELF" in fact for fact in result["facts"]))
        self.assertTrue(any("RISC-V 默认配置" in fact and "kernel-rv" in fact for fact in result["facts"]))
        self.assertTrue(any("LoongArch 默认配置" in fact and "ls2k1000_dp.dtb" in fact for fact in result["facts"]))
        self.assertTrue(any("LoongArch QEMU 配置" in fact and "kernel-la-qemu" in fact for fact in result["facts"]))
        self.assertTrue(any("RISC-V 默认配置" in fact and "用户命令提示符" in fact for fact in result["facts"]))
        self.assertTrue(any("LoongArch QEMU 配置" in fact and "未观察到用户命令提示符" in fact for fact in result["facts"]))
        self.assertTrue(any("LoongArch QEMU 适配版" in fact and "进入用户命令提示符" in fact for fact in result["facts"]))
        self.assertTrue(any("cd /proc" in fact for fact in result["facts"]))
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp) / "recovery.json"
            path.write_text(json.dumps({**record, "lock_sha256": "0" * 64}), encoding="utf-8")
            other_facts = dependency_evidence(project, commit, path)["facts"]
            self.assertFalse(any("3b2a7397" in fact or "ls2k1000_dp.dtb" in fact for fact in other_facts))
            record["candidate_check"] = {"commits_checked": 1, "anchor_count": 6,
                                         "best_anchor_count": 6, "exact_match_lib_trees": []}
            path.write_text(json.dumps(record), encoding="utf-8")
            self.assertIn("0 种 lib", dependency_evidence(project, commit, path)["facts"][-1])
            del record["candidate_check"]
            record["archive_check"] = {"anchors": {"kernel": {"content_matches": True, "object_matches": False}},
                                       "matching_local_names": ["osfs"], "candidate_lib": {"file": "candidate-lib.zip"},
                                       "vendor_candidates": [{"name": "demo"}]}
            path.write_text(json.dumps(record), encoding="utf-8")
            facts = dependency_evidence(project, commit, path)["facts"]
            self.assertTrue(any("0 项" in fact and "1 个清单" in fact for fact in facts))
            self.assertTrue(any("candidate-lib.zip" in fact for fact in facts))
            self.assertIn("仍待原始 .crate", facts[-1])
            path.write_text('{"project":"2025_nighthawkos","commit":"old"}')
            with self.assertRaises(ValueError):
                dependency_evidence(project, "old", path)

    def test_userspace_results_follow_the_exact_kernel_and_build(self):
        data = Path(__file__).resolve().parents[1] / "src/osinsight/data"
        build = json.loads((data / "nighthawk_build_check.json").read_bytes())
        manifest = EVIDENCE / "nighthawk_dependency_recovery.json"
        profile = {"basic_markers": {"yield.sh": {"started": False, "ended": False}},
                   "basic_exit_codes": {"yield": 0}, "busybox_verdicts": [
                       {"command": "ls", "status": "success"}, {"command": "kill 10", "status": "fail"}],
                   "busybox_unreported": ["find"], "uname_machine": "RISC-V test"}
        run = {"competition_commit": build["competition_commit"], "candidate_commit": build["candidate_commit"],
               "suite_commit": "12345678", "suite_repository": "test", "profiles": {
                   "riscv64": dict(profile, kernel_sha256=build["results"]["riscv64"]["elf"]["sha256"]),
                   "loongarch64": dict(profile, kernel_sha256=build["loongarch_virt_adaptation"]["kernel_sha256"])}}
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            local = root / "recovery.json"
            local.write_bytes(manifest.read_bytes())
            companion = root / "userspace-result.json"

            def report():
                return dependency_evidence("2025_nighthawkos", build["competition_commit"], local)

            with patch("osinsight.data.recovery_evidence._LOCAL_USER_TEST", root / "absent"):
                self.assertNotIn("userspace", report())
            companion.write_text(json.dumps(run))
            rv, la = report()["userspace"]["rows"]
            self.assertFalse(rv["wrong_machine"])
            self.assertTrue(la["wrong_machine"])
            self.assertEqual((rv["basic_script"], rv["basic_zero"], rv["busybox"]), ("0/1", "1/1", "1/2"))
            self.assertEqual(rv["basic_incomplete"], ["yield.sh"])
            self.assertEqual(la["busybox_failed"], ["kill 10"])
            self.assertEqual(la["busybox_unreported"], ["find"])
            run["profiles"]["loongarch64"]["kernel_sha256"] = build["loongarch_qemu"]["elf"]["sha256"]
            companion.write_text(json.dumps(run))
            self.assertEqual(report()["userspace"]["rows"], [rv])
            for field in ("candidate_commit", "competition_commit"):
                companion.write_text(json.dumps({**run, field: "other"}))
                self.assertNotIn("userspace", report())
            companion.write_bytes(b"{")
            partial = report()
            self.assertNotIn("userspace", partial)
            self.assertTrue(any("实测文件读取失败" in fact for fact in partial["facts"]))
