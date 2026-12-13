"""Recover pinned NightHawkOS crates from local sources, optionally fetching missing crates.io archives."""

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from hashlib import file_digest, sha256
from http.client import HTTPException
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import tomllib
from urllib.request import urlopen
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo


SNAPSHOT = "db76d0767aaf6697364aab7508b4593bce2b345b"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def tree(repo, commit, paths=()):
    entries = {}
    for entry in git(repo, "ls-tree", "-rz", commit, "--", *paths).split(b"\0"):
        if entry:
            header, name = entry.split(b"\t", 1)
            mode, kind, oid = header.decode("ascii").split()
            if paths or (kind == "blob" and mode in {"100644", "100755"}):
                entries[name.decode("utf-8", errors="surrogateescape")] = (oid, mode)
    return entries


@contextmanager
def blobs(repo):
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        def read(oid):
            process.stdin.write(oid.encode("ascii") + b"\n")
            process.stdin.flush()
            header = process.stdout.readline().split()
            if len(header) != 3 or header[1] != b"blob":
                raise ValueError(f"Unavailable blob {oid}")
            size = int(header[2])
            data = process.stdout.read(size)
            if len(data) != size or process.stdout.read(1) != b"\n":
                raise ValueError(f"Incomplete blob {oid}")
            return data
        try:
            yield read
        finally:
            process.stdin.close()


def safe_name(name):
    parts = name.split("/")
    def reserved(part):
        if hasattr(os.path, "isreserved"):
            return os.path.isreserved(part)
        return PureWindowsPath(part).is_reserved()
    return (bool(name) and all(p not in {"", ".", ".."} and not reserved(p)
                               and not p.endswith((" ", ".")) for p in parts)
            and not re.search(r'[\\:\x00-\x1f<>|"?*]', name))


def verified_vendor(read, entries, directory, metadata, package):
    files = metadata.get("files")
    if not isinstance(files, dict) or "Cargo.toml" not in files:
        return None
    contents = {}
    for name, expected in files.items():
        if not safe_name(name) or name.casefold() == ".cargo-checksum.json":
            return None
        record = entries.get(f"{directory}/{name}")
        if record is None:
            return None
        data = read(record[0])
        if sha256(data).hexdigest() != expected:
            return None
        contents[name] = (data, record[1])
    try:
        manifest = tomllib.loads(contents["Cargo.toml"][0].decode("utf-8")).get("package")
    except ValueError:
        return None
    if not isinstance(manifest, dict) or (manifest.get("name"), manifest.get("version")) != (package["name"], package["version"]):
        return None
    return contents


def save_package(root, package, contents):
    target = root / f"{package['name']}-{package['version']}"
    if len({name.casefold() for name in contents}) != len(contents):
        raise ValueError("Package has case-colliding paths")
    target.mkdir()
    checks = {}
    for name, (data, mode) in sorted(contents.items()):
        dest = target.joinpath(*PurePosixPath(name).parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if mode == "100755":
            dest.chmod(0o755)
        checks[name] = sha256(data).hexdigest()
    (target / ".cargo-checksum.json").write_text(
        json.dumps({"files": checks, "package": package["checksum"]}, sort_keys=True), encoding="utf-8")
    return len(checks)


def restore_archive(archive, data, package, vendor):
    prefix = f"{package['name']}-{package['version']}/"
    contents = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as stream:
        for member in stream:
            if member.isdir():
                continue
            name = member.name.removeprefix(prefix)
            if (name == member.name or not member.isfile() or not safe_name(name)
                    or name.casefold() == ".cargo-checksum.json" or name in contents):
                raise ValueError(f"Unexpected package member in {archive.name}")
            contents[name] = (stream.extractfile(member).read(), "100755" if member.mode & 0o111 else "100644")
    if "Cargo.toml" not in contents:
        raise ValueError(f"Missing manifest in {archive.name}")
    return {"kind": "registry_archive", "archive": archive.name, "registry_url": registry_archive_url(package),
            "files": save_package(vendor, package, contents)}


def registry_archive_url(package):
    name = package["name"]
    return f"https://static.crates.io/crates/{name}/{name}-{package['version']}.crate"


def fetch_missing_archives(registry, recovered, cache, vendor):
    missing = [p for checksum, p in registry.items() if checksum not in recovered]
    cache.mkdir(parents=True, exist_ok=True)
    for index, package in enumerate(missing, 1):
        name = package["name"]
        filename = f"{name}-{package['version']}.crate"
        url = registry_archive_url(package)
        print(f"[{index}/{len(missing)}] {url}", flush=True)
        # Publish each verified archive independently so a later failure can resume from cache.
        with TemporaryDirectory(dir=cache) as scratch:
            staged = Path(scratch) / filename
            try:
                with urlopen(url, timeout=30) as response, staged.open("wb") as target:
                    shutil.copyfileobj(response, target)
            except (OSError, HTTPException) as error:
                raise OSError(f"Could not fetch {filename}: {error}. Rerun with the same crate cache.") from error
            data = staged.read_bytes()
            checksum = sha256(data).hexdigest()
            if checksum != package["checksum"]:
                raise ValueError(f"{filename}: expected SHA-256 {package['checksum']}, received {checksum}")
            staged.replace(cache / filename)
        recovered[checksum] = restore_archive(cache / filename, data, package, vendor)


def collect_git_candidates(donor, commit, entries, read, wanted, root):
    """Preserve matching package versions from donor snapshots separately from locked Git sources."""
    matches, locks = [], defaultdict(list)
    for name, (oid, _) in entries.items():
        path = PurePosixPath(name)
        if path.name not in {"Cargo.toml", "Cargo.lock"}:
            continue
        try:
            data = tomllib.loads(read(oid).decode("utf-8"))
        except ValueError:
            continue
        if path.name == "Cargo.toml":
            package = data.get("package")
            if isinstance(package, dict) and isinstance(package.get("version"), str):
                key = (package.get("name"), package["version"])
                if isinstance(key[0], str) and key in wanted:
                    matches.append((key, path.parent, oid))
        else:
            for package in data.get("package", []):
                if not isinstance(package, dict) or not all(isinstance(package.get(k), str) for k in ("name", "version")):
                    continue
                key = (package["name"], package["version"])
                if key in wanted:
                    locks[key].append({"path": name, "blob": oid, "source": package.get("source")})

    candidates = defaultdict(list)
    for key, directory, manifest_oid in matches:
        path = directory.as_posix()
        tree_oid = git(donor, "rev-parse", commit + ":" + ("" if path == "." else path)).decode().strip()
        dest = root / "candidate-git" / (tree_oid + ".zip")
        dest.parent.mkdir(exist_ok=True)
        members = tree(donor, tree_oid)
        if not members or not all(safe_name(n) for n in members):
            continue
        if not dest.exists():
            with ZipFile(dest, "x") as archive:
                for n, (blob, mode) in sorted(members.items()):
                    info = ZipInfo(n)
                    info.create_system = 3
                    info.external_attr = int(mode, 8) << 16
                    archive.writestr(info, read(blob), compress_type=ZIP_DEFLATED)
        with dest.open("rb") as stream:
            archive_hash = file_digest(stream, "sha256").hexdigest()
        candidates[key].append({"repo": donor.name, "commit": commit, "directory": path,
                                "tree": tree_oid, "manifest_blob": manifest_oid,
                                "donor_lock_records": locks[key], "regular_files": len(members),
                                "attachment": dest.relative_to(root).as_posix(), "sha256": archive_hash})
    return candidates


def recover(repos, cache, root, candidate_repo=None, candidate_rev=None, candidate_zip=None, *, fetch_missing=False):
    repo = repos / "2025_nighthawkos.git"
    lock = git(repo, "show", f"{SNAPSHOT}:Cargo.lock")
    packages = tomllib.loads(lock.decode())["package"]
    registry = {p["checksum"]: p for p in packages if p.get("source") == REGISTRY}
    if not all(safe_name(p["name"]) and safe_name(p["version"]) for p in registry.values()):
        raise ValueError("Invalid locked package name")
    vendor = root / "vendor"
    vendor.mkdir()
    recovered, rejected = {}, defaultdict(list)
    if cache:
        for checksum, p in registry.items():
            for archive in cache.rglob(f"{p['name']}-{p['version']}.crate"):
                data = archive.read_bytes()
                if sha256(data).hexdigest() == checksum:
                    recovered[checksum] = restore_archive(archive, data, p, vendor)
                    break
                rejected[checksum].append({"archive": archive.name, "reason": "archive_checksum_mismatch"})
    donors = []
    git_objects = defaultdict(list)
    git_candidates = defaultdict(list)
    wanted_git = {(p["name"], p["version"]) for p in packages if p.get("source", "").startswith("git+")}
    pins = [p["source"].split("#")[-1] for p in packages if p.get("source", "").startswith("git+")]
    donor_repos = sorted(repos.glob("*.git")) + sorted((repos.parent / "submodules").glob("*/*.git"))
    for donor in donor_repos:
        head = git(donor, "rev-parse", "HEAD^{commit}").decode().strip()
        entries = tree(donor, head)
        donors.append({"repo": donor.name, "commit": head})
        probe = subprocess.check_output(["git", "-C", str(donor), "cat-file", "--batch-check"],
                                        input=("\n".join(pins) + "\n").encode())
        for line in probe.decode().splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] == "commit":
                git_objects[parts[0]].append(donor.name)
        with blobs(donor) as read:
            found = collect_git_candidates(donor, head, entries, read, wanted_git, root)
            for key, candidates in found.items():
                git_candidates[key].extend(candidates)
            for path, (oid, _) in entries.items():
                if not path.endswith("/.cargo-checksum.json"):
                    continue
                metadata = json.loads(read(oid))
                checksum = metadata.get("package")
                if checksum not in registry or checksum in recovered:
                    continue
                directory = path.rsplit("/", 1)[0]
                source = {"repo": donor.name, "commit": head, "directory": directory, "checksum_blob": oid}
                content = verified_vendor(read, entries, directory, metadata, registry[checksum])
                if content is None:
                    rejected[checksum].append({**source, "reason": "file_list_or_contents_differ"})
                    continue
                recovered[checksum] = {"kind": "donor_vendor", **source,
                                       "files": save_package(vendor, registry[checksum], content)}
    local_paths = defaultdict(set)
    for name in ("kernel", "user"):
        manifest = tomllib.loads(git(repo, "show", f"{SNAPSHOT}:{name}/Cargo.toml").decode())
        for table in ("dependencies", "build-dependencies"):
            for dep, spec in manifest.get(table, {}).items():
                if isinstance(spec, dict) and spec.get("path", "").startswith("../lib/"):
                    local_paths[dep].add(spec["path"].removeprefix("../").rstrip("/"))
    rows = []
    for p in packages:
        row = {k: p[k] for k in ("name", "version", "source", "checksum") if k in p}
        if p.get("source") == REGISTRY:
            checksum = p["checksum"]
            row["status"] = "restored" if checksum in recovered else "missing_registry"
            if checksum in recovered:
                row["provenance"] = recovered[checksum]
            if checksum in rejected:
                row["rejected_candidates"] = rejected[checksum]
        elif p.get("source", "").startswith("git+"):
            pin = p["source"].split("#")[-1]
            row.update(status="pinned_git_source_needed", git_commit=pin, local_git_objects=git_objects[pin])
            if candidates := git_candidates.get((row["name"], row["version"])):
                row["source_candidates"] = candidates
        else:
            row["status"] = "in_submission" if p["name"] in {"kernel", "user_lib"} else "missing_local"
            if dirs := local_paths.get(p["name"]):
                row["declared_paths"] = sorted(dirs)
        rows.append(row)
    (root / "Cargo.lock").write_bytes(lock)
    anchors = {name: git(repo, "rev-parse", f"{SNAPSHOT}:{name}").decode().strip() for name in
               ("kernel", "user", "Cargo.toml", "Cargo.lock", ".cargo/config.toml", "rust-toolchain.toml")}
    manifest = {"project": "2025_nighthawkos", "commit": SNAPSHOT, "version_anchors": anchors,
                "tree": git(repo, "rev-parse", SNAPSHOT + "^{tree}").decode().strip(),
                "lock_sha256": sha256(lock).hexdigest(), "donors": donors,
                "counts": dict(Counter(row["status"] for row in rows)), "packages": rows}
    if candidate_zip:
        from nighthawk_archive import inspect_archive
        inventory = tree(repo, SNAPSHOT, paths=anchors)
        manifest["archive_check"] = inspect_archive(candidate_zip, inventory, manifest, root,
                                                    registry=registry, recovered=recovered, rejected=rejected)
    if fetch_missing:
        fetch_missing_archives(registry, recovered, cache, vendor)
    if candidate_zip or fetch_missing:
        for row in rows:
            if row.get("source") != REGISTRY:
                continue
            checksum = row["checksum"]
            if checksum in recovered:
                row.update(status="restored", provenance=recovered[checksum])
            if checksum in rejected:
                row["rejected_candidates"] = rejected[checksum]
        manifest["counts"] = dict(Counter(row["status"] for row in rows))
    if candidate_repo:
        from nighthawk_candidate import compare_candidate
        manifest["candidate_check"] = compare_candidate(candidate_repo, candidate_rev, manifest)
    (root / "recovery.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    counts = manifest["counts"]
    restored = counts.get("restored", 0)
    lines = [
        "# NightHawkOS 构建依赖恢复记录", "",
        f"比赛提交 `{SNAPSHOT}`，原始 Cargo.lock 的 SHA-256 为 `{manifest['lock_sha256']}`。", "",
        f"注册表依赖 {len(registry)} 个，已恢复 {restored} 个目录，仍缺 {len(registry) - restored} 个。"
        "目录使用包名加版本号命名，供 Cargo 的 vendor 目录源读取。", "",
        "从其他固定快照恢复时，先匹配锁文件与包清单的 package 校验值，再逐一核对清单内每个文件的 SHA-256。"
        "从原始 .crate 恢复时，直接对归档字节核验锁文件校验值。每个包的来源、核验方式及文件数见 recovery.json。", "",
        "## 已定位版本的 Git 依赖", "",
        "| 包 | 锁定提交 | 本地含该提交的仓库 |", "| --- | --- | --- |",
        *[f"| {p['name']} | `{p['git_commit']}` | {', '.join(p['local_git_objects']) or '未找到'} |"
          for p in rows if "git_commit" in p], "",
        "## 仍需源码的项目内依赖", "",
        "清单明确引用的目录：" + "、".join(f"`{path}`" for paths in local_paths.values() for path in sorted(paths)) + "。", "",
        "另外两个本地包 ext4 和 fat32 出现在锁文件中。锁文件没有记载它们的路径与 Git 提交。", "",
        "## 与开发版比对的依据", "",
        "比赛提交本身是根提交。以下对象 ID 可以用来对照候选开发版哪些部分与比赛提交逐字节一致。"
        "锁文件和已提交目录都相同，仍需额外的构建记录或发布归档来确认被省略目录的原始版本。", "",
        "| 提交中的目录或文件 | 固定 Git 对象 ID |", "| --- | --- |",
        *[f"| `{name}` | `{oid}` |" for name, oid in anchors.items()], "",
        "## 尚缺的注册表包", "",
        "、".join(f"`{p['name']} {p['version']}`" for p in rows if p["status"] == "missing_registry") or "已全部恢复。",
        "", "补到本地的 .crate 归档可用恢复脚本的 --crate-cache 参数导入。", "",
    ]
    if git_candidates:
        lines.extend(["## 同名同版本的 Git 依赖源码线索", "",
                      "来源目录中的普通文件已保存到 candidate-git/。供体锁文件同时可能记录其他同名包的来源，"
                      "每条记录保留原路径。比赛锁定提交与候选目录的对应关系仍待验证。", "",
                      "| 包 | 供体仓库 | 固定源码路径 | 候选附件 |", "| --- | --- | --- | --- |"])
        for row in rows:
            for candidate in row.get("source_candidates", []):
                lines.append(f"| {row['name']} {row['version']} | {candidate['repo']} | "
                             f"`{candidate['directory']}` | [源码 ZIP]({candidate['attachment']}) |")
        lines.append("")
    if check := manifest.get("candidate_check"):
        scope = "本次仅用比赛原提交自检。" if check["baseline_only"] else "本次核对指定候选仓库。"
        lines.extend(["## 候选版本核对", "", scope,
                      f"检查了 {check['commits_checked']} 个提交。最佳匹配为 {check['best_anchor_count']} / {check['anchor_count']} 个指纹。",
                      f"全部指纹吻合的候选中有 {len(check['exact_match_lib_trees'])} 种不同的 lib 目录对象。",
                      "下表列出各组的一个代表提交。清单匹配数要求包名、版本、已声明的路径和库入口源码都能核对。",
                      "", "| 代表提交 | 相符指纹 | lib 目录对象 | 清单匹配的本地包 |",
                      "| --- | --- | --- | --- |"])
        for row in check["candidates"]:
            matched = {p["name"] for p in row["local_packages"] if p["version_matches"] and
                       p["declared_path_matches"] is not False and p["library_source_blob"]}
            lines.append(f"| `{row['commit']}` | {len(row['matched'])}/{check['anchor_count']} | "
                         f"{row['lib_tree'] or '无'} | {len(matched)} |")
        lines.extend(["", f"相关候选组共 {check['candidate_group_count']} 组，显示 {len(check['candidates'])} 组。"
                      "逐项对象 ID 见 recovery.json。候选源码与比赛实际使用版本的关系仍需发布或构建记录佐证。", ""])
    if check := manifest.get("archive_check"):
        lines.extend(["## 源码 ZIP 核对", "", f"归档 SHA-256 · `{check['sha256']}`", "",
                      "| 比赛路径 | 文件内容 | Git 对象指纹 |", "| --- | --- | --- |"])
        for name, anchor in check["anchors"].items():
            status = "一致" if anchor["object_matches"] else "权限元数据不足" if (
                anchor["content_matches"] and anchor["unknown_modes"] and not anchor["mode_differences"]) else "有差异"
            lines.append(f"| `{name}` | {'一致' if anchor['content_matches'] else '有差异'} | {status} |")
        lines.extend(["", f"候选源码中包名、版本、声明路径和库入口相符的本地包有 {len(check['matching_local_names'])} 个。"])
        if vendor_candidates := check["vendor_candidates"]:
            lines.extend(["", f"另有 {len(vendor_candidates)} 个注册表包通过了 ZIP 自带的逐文件校验，"
                          "已存入 candidate-vendor/。各包的原始 .crate 归档核验结果见 recovery.json 的 packages 条目。"])
        if item := check.get("candidate_lib"):
            lines.extend(["", f"候选目录保存在 `{item['file']}`。其比赛版本归属仍需原始发布或构建记录佐证。"])
        lines.append("")
    (root / "恢复说明.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(manifest["counts"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repos", type=Path, required=True)
    parser.add_argument("--crate-cache", type=Path, help="Optional directory containing original .crate files.")
    parser.add_argument("--fetch-missing", action="store_true",
                        help="Download remaining crates.io archives into --crate-cache and verify them against Cargo.lock.")
    parser.add_argument("--output", type=Path, required=True)
    candidates = parser.add_mutually_exclusive_group()
    candidates.add_argument("--candidate-repo", type=Path, help="Local development Git repository to compare by fixed object IDs.")
    candidates.add_argument("--candidate-zip", type=Path, help="Local source ZIP to compare with the fixed competition tree.")
    parser.add_argument("--candidate-rev", help="Check only this candidate revision. Defaults to all local refs.")
    args = parser.parse_args()
    if args.fetch_missing and not args.crate_cache:
        parser.error("--fetch-missing requires --crate-cache")
    if args.crate_cache and args.fetch_missing and args.crate_cache.resolve().is_relative_to(args.output.resolve()):
        parser.error("choose a crate cache outside the output directory so interrupted downloads can resume")
    if args.candidate_rev and not args.candidate_repo:
        parser.error("--candidate-rev requires --candidate-repo")
    if args.candidate_zip and not args.candidate_zip.is_file():
        parser.error("--candidate-zip requires an existing ZIP file")
    if args.output.exists():
        parser.error("choose a new output directory")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as stage:
        root = Path(stage) / "recovery"
        root.mkdir()
        if args.fetch_missing:
            print("Checking local snapshots and cached archives against Cargo.lock...", flush=True)
        try:
            recover(args.repos, args.crate_cache, root, args.candidate_repo, args.candidate_rev, args.candidate_zip,
                    fetch_missing=args.fetch_missing)
        except (BadZipFile, OSError, ValueError) as error:
            parser.exit(1, f"Recovery failed: {error}\n")
        root.rename(args.output)


if __name__ == "__main__":
    main()
