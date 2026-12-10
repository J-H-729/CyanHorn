from __future__ import annotations

from lzma import LZMAError
import os
from pathlib import Path, PureWindowsPath
import re
from stat import S_IFMT, S_IFREG
import subprocess
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile
import zlib

from osinsight.data import KernPrismLoader
from index_c_project import IndexerUnavailable, prepare_index

MAX_ZIP_BYTES = 16 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_SOURCE_FILE_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 2048


class UploadError(ValueError):
    """An upload problem that can be shown to the user."""


def _git(repo: Path, *args: str, data: bytes = b"", env: dict[str, str] | None = None) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=data, capture_output=True, check=True, env=env, timeout=30,
    ).stdout.strip()


def _archive_entries(archive: ZipFile):
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise UploadError(f"ZIP 最多允许 {MAX_ENTRIES} 个条目。")
    seen = set()
    size = 0
    for entry in entries:
        path = entry.orig_filename
        if entry.is_dir() or not path.endswith((".c", ".rs")):
            continue
        parts = path.split("/")
        if (
            any(part.casefold() in {"", ".", "..", ".git"} for part in parts)
            or re.search(r"[\x00-\x1f\x7f:\\]", path)
            or S_IFMT(entry.external_attr >> 16) not in {0, S_IFREG}
            or path in seen
        ):
            raise UploadError("ZIP 中存在无效或重复的源码路径。")
        size += entry.file_size
        if entry.file_size > MAX_SOURCE_FILE_BYTES or size > MAX_UNCOMPRESSED_BYTES:
            raise UploadError("解压后的源码总量不能超过 32 MiB，单文件不能超过 2 MiB。")
        seen.add(path)
        yield entry


def prepare_uploaded_project(upload, workspace: Path) -> tuple[KernPrismLoader, Path]:
    filename = PureWindowsPath(upload.filename or "")
    if filename.suffix.lower() != ".zip":
        raise UploadError("请选择 ZIP 压缩包。")
    repo = workspace / "source.git"
    _git(workspace, "init", "--bare", "--template=", "--object-format=sha1", repo.name)
    index_entries = []
    has_rust = False
    try:
        with ZipFile(upload.stream) as archive:
            for entry in _archive_entries(archive):
                has_rust |= entry.filename.endswith(".rs")
                blob = _git(repo, "hash-object", "-w", "--stdin", data=archive.read(entry))
                index_entries.append(b"100644 " + blob + b"\t" + entry.filename.encode("utf-8") + b"\0")
    except UploadError:
        raise
    except (BadZipFile, EOFError, LZMAError, RuntimeError, zlib.error) as error:
        raise UploadError("无法读取 ZIP，请上传完整、未加密的压缩包。") from error
    if not index_entries:
        raise UploadError("ZIP 中没有 .c 或 .rs 源码文件。")
    _git(repo, "update-index", "-z", "--index-info", data=b"".join(index_entries))
    tree = _git(repo, "write-tree").decode("ascii")
    env = os.environ.copy()
    for role in ("AUTHOR", "COMMITTER"):
        env.update({
            f"GIT_{role}_NAME": "CyanHorn",
            f"GIT_{role}_EMAIL": "snapshot@cyan-horn.invalid",
            f"GIT_{role}_DATE": "2000-01-01T00:00:00+00:00",
        })
    message = b"CyanHorn source upload\n" if has_rust else b"CyanHorn C source upload\n"
    commit = _git(repo, "-c", "commit.gpgSign=false", "commit-tree", tree, data=message, env=env).decode("ascii")
    output = workspace / "index"
    try:
        prepare_index(SimpleNamespace(
            repo=repo, commit=commit, project_id=f"upload_{commit[:16]}",
            project_name=filename.stem[:100], repository_url=None, architecture=None,
            source_prefix=".", output=output,
        ), include_history=False)
    except (ValueError, IndexerUnavailable) as error:
        raise UploadError(str(error)) from error
    return KernPrismLoader(output), repo
