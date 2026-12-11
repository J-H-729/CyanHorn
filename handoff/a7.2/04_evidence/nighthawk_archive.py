"""Inspect the bytes of a source ZIP without checking out or running the candidate."""

from hashlib import file_digest, sha1, sha256
import json
from collections import defaultdict
from pathlib import PurePosixPath
import shutil
import stat
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from nighthawk_candidate import inspect_local_packages
from recover_nighthawk_vendor import restore_archive, safe_name, save_package, verified_vendor


def source_entries(archive):
    files, directories, spellings = {}, set(), {}
    total = 0
    if len(archive.infolist()) > 120_000:
        raise ValueError("Too many ZIP entries")
    for info in archive.infolist():
        path = info.orig_filename.removesuffix("/")
        if not safe_name(path) or ".git" in path.casefold().split("/"):
            raise ValueError(f"Invalid source ZIP path: {path!r}")
        mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
        if mode not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG) or info.flag_bits & 1:
            raise ValueError(f"Unsupported ZIP entry: {path!r}")
        parents = [parent.as_posix() for parent in PurePosixPath(path).parents if parent.parts]
        for name in [path, *parents]:
            if spellings.setdefault(name.casefold(), name) != name:
                raise ValueError(f"Case-colliding ZIP paths: {name!r}")
        if any(parent in files for parent in parents) or path in files or (not info.is_dir() and path in directories):
            raise ValueError(f"Conflicting ZIP entry: {path!r}")
        directories.update(parents)
        if info.is_dir():
            directories.add(path)
        else:
            total += info.file_size
            if info.file_size > 128 * 1024**2 or total > 2 * 1024**3:
                raise ValueError("Source ZIP exceeds the supported uncompressed size")
            files[path] = info
    # GitHub archives have one outer directory. Some archivers add a metadata directory.
    files = {p: i for p, i in files.items() if not p.startswith("__MACOSX/")}
    roots = {p.partition("/")[0] for p in files}
    prefix = next(iter(roots)) + "/" if len(roots) == 1 and "Cargo.toml" not in files else ""
    files = {p.removeprefix(prefix): i for p, i in files.items()}
    if "Cargo.toml" not in files:
        raise ValueError("Source ZIP must contain the workspace Cargo.toml at its root or in one enclosing directory")
    return prefix, files


def recover_zip_packages(archive, entries, digest, registry, recovered, rejected, output):
    archives = {f"{p['name']}-{p['version']}.crate": checksum for checksum, p in registry.items()}
    directories = defaultdict(dict)
    for name, info in entries.items():
        checksum = archives.get(name.rsplit("/", 1)[-1])
        if checksum and checksum not in recovered:
            data = archive.read(info)
            source = {"archive_sha256": digest, "entry": name}
            if sha256(data).hexdigest() == checksum:
                provenance = restore_archive(PurePosixPath(name), data, registry[checksum], output / "vendor")
                recovered[checksum] = {**provenance, **source}
            else:
                rejected[checksum].append({**source, "reason": "archive_checksum_mismatch"})
        parts = name.split("/", 2)
        if len(parts) == 3 and parts[0] == "vendor":
            directories[parts[1]][parts[2]] = info
    candidates = {}
    for directory, members in sorted(directories.items()):
        checksum_file = members.get(".cargo-checksum.json")
        if checksum_file is None:
            continue
        try:
            metadata = json.loads(archive.read(checksum_file))
        except (UnicodeError, ValueError):
            continue
        checksum = metadata.get("package") if isinstance(metadata, dict) else None
        if not isinstance(checksum, str) or checksum not in registry or checksum in recovered or checksum in candidates:
            continue
        provenance = {"kind": "archive_vendor", "archive_sha256": digest, "directory": "vendor/" + directory}
        files = metadata.get("files")
        if not isinstance(files, dict) or set(files) != members.keys() - {".cargo-checksum.json"}:
            rejected[checksum].append({**provenance, "reason": "file_inventory_differs"})
            continue
        records = {f"vendor/{directory}/{name}": (info, "100755" if info.external_attr >> 16 & stat.S_IXUSR else "100644")
                   for name, info in members.items()}
        contents = verified_vendor(archive.read, records, provenance["directory"], metadata, registry[checksum])
        if contents is None:
            rejected[checksum].append({**provenance, "reason": "file_list_or_contents_differ"})
            continue
        dest = output / "candidate-vendor"
        dest.mkdir(exist_ok=True)
        pkg = registry[checksum]
        candidates[checksum] = {**provenance, "name": pkg["name"], "version": pkg["version"],
                                "declared_checksum": checksum, "files": save_package(dest, pkg, contents)}
    return list(candidates.values())


def inspect_archive(path, expected_files, manifest, output, *, registry, recovered, rejected):
    with path.open("rb") as source:
        digest = file_digest(source, "sha256").hexdigest()
        source.seek(0)
        with ZipFile(source) as archive:
            prefix, entries = source_entries(archive)
            ids = {}

            def blob_id(name):
                if name not in entries:
                    return None
                if name not in ids:
                    info = entries[name]
                    h = sha1(f"blob {info.file_size}\0".encode("ascii"))
                    with archive.open(info) as stream:
                        for block in iter(lambda: stream.read(1024**2), b""):
                            h.update(block)
                    ids[name] = h.hexdigest()
                return ids[name]

            anchors = {}
            for name, ref in manifest["version_anchors"].items():
                def belongs(p):
                    return p == name or p.startswith(name + "/")
                expected = {p for p in expected_files if belongs(p)}
                actual = {p for p in entries if belongs(p)}
                changed, mode_differences, unknown_modes = [], [], 0
                for p in sorted(actual & expected):
                    oid, mode = expected_files[p]
                    if blob_id(p) != oid:
                        changed.append(p)
                    if name not in {"kernel", "user"}:
                        continue  # An individual Git blob ID excludes its file mode.
                    info = entries[p]
                    bits = info.external_attr >> 16
                    if info.create_system != 3 or not bits:
                        unknown_modes += 1
                    elif mode not in {"100755", "100644"} or (mode == "100755") != bool(bits & stat.S_IXUSR):
                        mode_differences.append(p)
                matches = bool(expected) and expected == actual and not changed
                anchors[name] = {"expected_object": ref, "content_matches": matches,
                                 "object_matches": matches and not mode_differences and not unknown_modes,
                                 "unknown_modes": unknown_modes, "mode_differences": mode_differences,
                                 "changed": changed, "missing": sorted(expected - actual), "extra": sorted(actual - expected)}

            expected_local = {p["name"]: p for p in manifest["packages"] if p["status"] == "missing_local"}
            paths = [p[4:] for p in entries if p.startswith("lib/") and p.endswith("/Cargo.toml")]
            local = inspect_local_packages(paths, archive.read(entries["Cargo.toml"]),
                                           lambda p: blob_id("lib/" + p),
                                           lambda p: archive.read(entries["lib/" + p]), expected_local)
            matching_names = sorted({p["name"] for p in local if p["version_matches"] and
                                     p["declared_path_matches"] is not False and p["library_source_blob"]})
            result = {"archive": path.name, "sha256": digest, "prefix": prefix, "anchors": anchors,
                      "local_packages": local, "matching_local_names": matching_names}
            result["vendor_candidates"] = recover_zip_packages(archive, entries, digest, registry, recovered, rejected, output)
            if matching_names and all(a["content_matches"] and not a["mode_differences"] for a in anchors.values()):
                # Preserve the complete candidate tree, including nested crates and shared files.
                attachment = "candidate-lib.zip"
                with ZipFile(output / attachment, "x", ZIP_DEFLATED) as dest:
                    for p, info in sorted(entries.items()):
                        if not p.startswith("lib/"):
                            continue
                        target = ZipInfo(p, info.date_time)
                        target.create_system, target.external_attr = info.create_system, info.external_attr
                        target.compress_type = ZIP_DEFLATED
                        with archive.open(info) as src, dest.open(target, "w") as dst:
                            shutil.copyfileobj(src, dst, 1024**2)
                with (output / attachment).open("rb") as stream:
                    result["candidate_lib"] = {"file": attachment, "sha256": file_digest(stream, "sha256").hexdigest()}
            return result
