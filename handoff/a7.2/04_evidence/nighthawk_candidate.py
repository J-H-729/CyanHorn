"""Compare a local development repository with the recorded competition Git objects."""

from contextlib import contextmanager
from functools import lru_cache
import os
from pathlib import PurePosixPath
import subprocess
import tomllib


@contextmanager
def repository_objects(repo):
    env = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1"}
    args = ["git", "-C", str(repo)]

    def git(*options):
        return subprocess.check_output([*args, *options], env=env)

    if git("rev-parse", "--show-object-format").strip() != b"sha1":
        raise ValueError("Candidate repository must use the same SHA-1 Git object format as the fixed snapshot")
    with subprocess.Popen([*args, "cat-file", "--batch"], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        def read(oid, kind):
            process.stdin.write(oid.encode("ascii") + b"\n")
            process.stdin.flush()
            header = process.stdout.readline().split()
            if len(header) != 3 or header[1] != kind:
                raise ValueError(f"Unavailable {kind.decode()} object {oid}")
            size = int(header[2])
            data = process.stdout.read(size)
            if len(data) != size or process.stdout.read(1) != b"\n":
                raise ValueError(f"Incomplete Git object {oid}")
            return data

        @lru_cache(maxsize=256)
        def children(tree_oid):
            raw = read(tree_oid, b"tree")
            result = {}
            start = 0
            while start < len(raw):
                end = raw.index(b"\0", start)
                mode, name = raw[start:end].split(b" ", 1)
                oid = raw[end + 1:end + 21].hex()
                result[name.decode(errors="surrogateescape")] = (mode, oid)
                start = end + 21
            return result

        def lookup(root, path, *, directory=False):
            parts = PurePosixPath(path).parts
            for i, part in enumerate(parts):
                entry = children(root).get(part)
                if entry is None:
                    return None
                mode, root = entry
                if directory or i < len(parts) - 1:
                    if mode != b"40000":
                        return None
                elif mode not in {b"100644", b"100755"}:
                    return None
            return root

        try:
            yield git, lookup, read
        finally:
            process.stdin.close()


def inspect_local_packages(paths, root_manifest, file_id, read, expected):
    """Check manifests relative to lib/ using the source bytes and identity supplied by the caller."""
    workspace = {}
    if root_manifest is not None:
        try:
            inherited = tomllib.loads(root_manifest.decode()).get("workspace", {}).get("package", {})
            if isinstance(inherited, dict):
                workspace = inherited
        except (ValueError, AttributeError):
            pass
    packages = []
    for path in sorted(paths):
        manifest_oid = file_id(path)
        if not manifest_oid:
            continue
        try:
            package = tomllib.loads(read(path).decode())
        except ValueError:
            continue
        info = package.get("package")
        if not isinstance(info, dict) or not isinstance(info.get("name"), str) or info["name"] not in expected:
            continue
        wanted = expected[info["name"]]
        version = info.get("version")
        if version == {"workspace": True}:
            version = workspace.get("version")
        directory = PurePosixPath(path).parent
        target = package.get("lib", {})
        crate_path = target.get("path", "src/lib.rs") if isinstance(target, dict) else None
        src = None
        if isinstance(crate_path, str) and crate_path and not PurePosixPath(crate_path).is_absolute() and ".." not in PurePosixPath(crate_path).parts:
            src = file_id(str(directory / crate_path))
        package_path = str(PurePosixPath("lib") / directory)
        packages.append({"name": info["name"], "path": package_path, "version": version,
                         "version_matches": version == wanted["version"],
                         "declared_path_matches": package_path in wanted["declared_paths"] if wanted.get("declared_paths") else None,
                         "manifest_blob": manifest_oid, "library_source_blob": src})
    return packages


def _local_packages(git, lookup, read, candidate, expected):
    tree = candidate["lib_tree"]
    if not tree:
        return []
    names = git("ls-tree", "-rz", "--name-only", tree).split(b"\0")
    paths = [name.decode(errors="surrogateescape") for name in names if name.rsplit(b"/", 1)[-1] == b"Cargo.toml"]
    root_oid = lookup(candidate["root_tree"], "Cargo.toml")
    return inspect_local_packages(paths, read(root_oid, b"blob") if root_oid else None,
                                  lambda path: lookup(tree, path), lambda path: read(lookup(tree, path), b"blob"), expected)


def compare_candidate(repo, revision, manifest):
    anchors = manifest["version_anchors"]
    expected = {p["name"]: p for p in manifest["packages"] if p["status"] == "missing_local"}
    with repository_objects(repo) as (git, lookup, read):
        if revision:
            selected = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
            refs = ["-1", selected]
        else:
            # --all covers all local refs (and HEAD), including side branches and tags.
            refs = ["--all"]
        commits = git("log", "--no-notes", "--no-decorate", "--no-show-signature", "--no-color",
                      "--format=%H %T", *refs, "--").decode().splitlines()
        if not commits:
            raise ValueError("Candidate repository contains no reachable commits")
        groups = {}
        for line in commits:
            commit, root = line.split()
            oids = {key: lookup(root, key, directory=key in {"kernel", "user"}) for key in anchors}
            lib = lookup(root, "lib", directory=True)
            vendor = lookup(root, "vendor", directory=True)
            signature = (tuple(oids.values()), lib, vendor)
            if signature in groups:
                groups[signature]["commit_count"] += 1
                continue
            matched = [key for key, oid in oids.items() if oid == anchors[key]]
            groups[signature] = {"commit": commit, "root_tree": root, "commit_count": 1, "matched": matched,
                                 "anchor_objects": oids, "lib_tree": lib, "vendor_tree": vendor}

        best = max(len(g["matched"]) for g in groups.values())
        best_lib = max((len(g["matched"]) for g in groups.values() if g["lib_tree"]), default=None)
        closest = sorted((g for g in groups.values() if len(g["matched"]) == best or
                          (g["lib_tree"] and len(g["matched"]) == best_lib)),
                         key=lambda g: (-len(g["matched"]), not g["lib_tree"], g["commit"]))
        exact_libs = sorted({g["lib_tree"] for g in groups.values() if g["lib_tree"] and len(g["matched"]) == len(anchors)})
        # Keep one representative with a lib even when many better matches omit that directory.
        shown = closest[:12]
        if best_lib is not None and not any(g["lib_tree"] for g in shown):
            shown[-1] = next(g for g in closest if g["lib_tree"])
        for row in shown:
            row["local_packages"] = _local_packages(git, lookup, read, row, expected)
        baseline_only = len(commits) == 1 and commits[0].split()[0] == manifest["commit"]
        return {"revision": revision or "--all", "baseline_only": baseline_only,
                "commits_checked": len(commits), "anchor_count": len(anchors),
                "best_anchor_count": best, "best_with_lib": best_lib, "candidate_group_count": len(closest),
                "exact_match_lib_trees": exact_libs, "candidates": shown}
