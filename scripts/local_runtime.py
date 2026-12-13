"""Discover local demo resources without editing .env or contacting a model provider."""
from __future__ import annotations

from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
DATA = "kernprism_a7_2_data"
ARCHIVE = "KernPrism_A7_2_public_analysis.zip"
DATA_SHA256 = "4f49f68f9ee621f65370ab0c428100e6c5b468898e5bbc724dfa12c89ff7c187"
MANIFEST_SHA256 = "f8e814da23862981648ef961a0317b2d64f13300526ec411dc9889e1374fe77c"
SOURCES = "KernPrism_A7_2_Source_Snapshots/repos"
LOCAL = "http://127.0.0.1:11434"
PREFERRED_MODEL = "modelscope.cn/Qwen/Qwen3-4B-GGUF:latest"


def asset_dirs(root, explicit=None):
    if explicit:
        return [explicit.expanduser().resolve()]
    return [root, root / "assets", root.parent, root.parent / "CyanHorn-validation"]


def find_dataset(roots, *, restore=True):
    for root in roots:
        folder = root / DATA
        if (folder / "version_manifest.json").is_file():
            return folder
        archive = root / ARCHIVE
        if archive.is_file() and restore:
            print("首次使用，正在校验并解压 A7.2 数据…", flush=True)
            subprocess.run([sys.executable, str(ROOT / "handoff/a7.2/restore_dataset.py"),
                            "--archive", str(archive), "--sha256", DATA_SHA256,
                            "--output", str(folder)], check=True)
            return folder
    raise ValueError(f"未找到 A7.2 数据。请用 --assets 指定含 {DATA} 或 {ARCHIVE} 的目录。")


def check_files(folder, *, pinned=False):
    manifest = folder / "SHA256SUMS.txt"
    if not manifest.is_file():
        raise ValueError("缺少 SHA256SUMS.txt，无法验证数据文件。")
    contents = manifest.read_bytes()
    if pinned and sha256(contents).hexdigest() != MANIFEST_SHA256:
        raise ValueError("校验清单与 A7.2 发布版不一致，请检查数据来源。")
    seen = set()
    for line in contents.decode("ascii").splitlines():
        expected, _, name = line.partition("  ")
        path = (folder / PurePosixPath(name)).resolve()
        if (not name or not path.is_relative_to(folder.resolve()) or name in seen
                or not re.fullmatch("[a-f0-9]{64}", expected)):
            raise ValueError("数据清单异常，请重新从原始 A7.2 压缩包恢复。")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"数据校验失败，文件为 {name}")
        seen.add(name)
    if not seen or "version_manifest.json" not in seen:
        raise ValueError("数据校验清单不完整。")
    return len(seen)


def source_count(rows, root, repo=None):
    if not shutil.which("git") or not (root or repo):
        return 0
    count = 0
    for row in rows:
        key, commit = row["project_id"], row["commit_sha"]
        if not re.fullmatch(r"[\w-]+", key) or not re.fullmatch("[0-9a-fA-F]{40,64}", commit):
            continue
        path = repo or root / (key + ".git")
        if not path.is_dir():
            continue
        try:
            check = subprocess.run(["git", "-C", str(path), "cat-file", "-e", commit + "^{commit}"],
                                   capture_output=True, timeout=5, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})
            count += check.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            continue
    return count


def ollama_models():
    with build_opener(ProxyHandler({})).open(LOCAL + "/api/tags", timeout=2) as response:
        body = json.load(response)
    return [m["name"] for m in body.get("models", []) if isinstance(m, dict) and m.get("name")]


def configure_model():
    """Only autodetect a loopback Ollama service when no provider was selected."""
    endpoint = os.getenv("LLM_BASE_URL", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    key = os.getenv("LLM_API_KEY", "").strip()
    if endpoint:
        parsed = urlsplit(endpoint)
        if parsed.hostname not in ("localhost", "127.0.0.1", "::1") or parsed.port != 11434:
            return False, "已配置其他模型服务，未探测" if key and model else "模型配置不完整"
    elif key and key != "ollama":
        return False, "已有模型配置，未自动连接"
    elif key == "ollama":
        # Keep the local placeholder key on loopback even if discovery fails.
        os.environ["LLM_BASE_URL"] = LOCAL + "/v1"
    try:
        installed = ollama_models()
    except (OSError, ValueError, AttributeError):
        return False, "无法连接 Ollama，可使用索引摘要"
    if not model:
        candidates = [name for name in installed if "embed" not in name.casefold()]
        model = PREFERRED_MODEL if PREFERRED_MODEL in candidates else next(
            (name for name in candidates if "qwen" in name.casefold()), next(iter(candidates), ""))
    if not model or (model not in installed and model + ":latest" not in installed):
        return False, "未找到指定模型，请检查 ollama list"
    os.environ.update(LLM_BASE_URL=endpoint or LOCAL + "/v1", LLM_MODEL=model, LLM_API_KEY=key or "ollama")
    return True, model


def inspect_runtime(args, loader, roots):
    catalog = loader.catalog()
    if not catalog:
        raise ValueError("作品目录为空。")
    if not args.historical_source_repo and not args.historical_source_root:
        discovered = next((folder / SOURCES for folder in roots if (folder / SOURCES).is_dir()), None)
        args.historical_source_root = (discovered if args.assets and discovered else
                                       loader.default_source_root() or discovered)
    if args.check and loader.format_version == "a7.2":
        print(f"已核对 {check_files(loader.data_root, pinned=args.strict)} 个数据文件")
    count = source_count(catalog, args.historical_source_root, args.historical_source_repo)
    model_ok, model = configure_model()
    try:
        from index_c_project import rust_definitions
        (_, definitions), = rust_definitions({"probe.rs": b"fn probe() {}"})
        rust = any(item["name"] == "probe" for item in definitions)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        rust = False
    try:
        import tree_sitter
        import tree_sitter_c
        tree_sitter.Parser(tree_sitter.Language(tree_sitter_c.language()))
        c_ready = True
    except (ImportError, TypeError, ValueError):
        c_ready = False
    return [
        (True, "作品索引", f"{loader.format_version.upper()} · {len(catalog)} 个快照"),
        (count == len(catalog), "源码提交", f"{count}/{len(catalog)} 可读取"
         + ("" if count == len(catalog) else "，请检查 Git 和 repos 路径")),
        (model_ok, "本机模型", model),
        (c_ready, "C 解析器", "已就绪" if c_ready else "请安装 c-index 依赖"),
        (rust, "Rust 解析器", "已就绪" if rust else "请安装 Node.js 并运行 npm install --prefix scripts"),
    ]
