"""Verify NightHawkOS Git dependency objects against the competition Cargo.lock."""

from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile
import tomllib


def verify_source(directory, url, pin):
    directory.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"}

    def git(*args, check=True):
        return subprocess.run(["git", "-c", "credential.interactive=false", "-C", str(directory), *args],
                              capture_output=True, env=env, timeout=120, check=check)

    if not (directory / "HEAD").is_file():
        git("init", "--bare", "--quiet")
    if git("rev-parse", "--is-bare-repository").stdout.strip() != b"true":
        raise ValueError(f"Git cache must be a bare repository: {directory}")
    ref = "refs/heads/pinned"
    cached = git("rev-parse", "--verify", ref, check=False)
    if cached.returncode or cached.stdout.decode().strip() != pin:
        git("fetch", "--quiet", "--no-tags", "--depth=1", "--no-recurse-submodules", url, f"{pin}:{ref}")
    if git("rev-parse", "--verify", ref + "^{commit}").stdout.decode().strip() != pin:
        raise ValueError(f"Commit mismatch for {pin}")
    git("fsck", "--full", "--no-reflogs", pin)
    tree = git("rev-parse", pin + "^{tree}").stdout.decode().strip()
    submodules = []
    for entry in git("ls-tree", "-rz", pin).stdout.split(b"\0"):
        if entry.startswith(b"160000 commit "):
            header, name = entry.split(b"\t", 1)
            submodules.append({"path": name.decode("utf-8", "backslashreplace"), "commit": header.split()[2].decode()})
    return {"url": url, "commit": pin, "tree": tree, "submodules": submodules}


def check_locked_sources(snapshot_repo, manifest, output, project, commit):
    lock = subprocess.check_output(["git", "--no-replace-objects", "-C", str(snapshot_repo), "show", f"{commit}:Cargo.lock"])
    raw = manifest.read_bytes()
    report = json.loads(raw)
    if (report["project"], report["commit"], report["lock_sha256"]) != (project, commit, sha256(lock).hexdigest()):
        raise ValueError("恢复清单与比赛提交的 Cargo.lock 不一致")
    locked = {(p["name"], p["version"], p["source"]) for p in tomllib.loads(lock.decode())["package"]
              if p.get("source", "").startswith("git+")}
    rows = [p for p in report["packages"] if p.get("source", "").startswith("git+")]
    if len(rows) != len(locked) or {(p["name"], p["version"], p["source"]) for p in rows} != locked:
        raise ValueError("恢复清单中的 Git 依赖与比赛锁文件不一致")
    verified = 0
    for index, row in enumerate(rows, 1):
        match = re.fullmatch(r"git\+(https://github\.com/[\w.-]+/[\w.-]+)(?:\?[^#]*)?#([0-9a-f]{40})", row["source"])
        if not match or match[2] != row["git_commit"]:
            raise ValueError(f"无效的锁定仓库或提交：{row['name']}")
        url, pin = match.groups()
        relative = Path("git-sources") / (pin + ".git")
        print(f"[{index}/{len(rows)}] {row['name']} · {pin}", flush=True)
        try:
            proof = verify_source(output.parent / relative, url, pin)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError) as error:
            detail = error.stderr.decode("utf-8", "replace").strip() if isinstance(error, subprocess.CalledProcessError) else str(error)
            print(f"  待核验 · {detail}", flush=True)
            row["git_check"] = {"verified": False}
            continue
        row["git_check"] = {**proof, "verified": True, "repository": relative.as_posix()}
        row["status"] = "pinned_git_commit_verified"
        row["local_git_objects"] = list(dict.fromkeys([*row["local_git_objects"], relative.as_posix()]))
        verified += 1
        print(f"  提交和源码树已核验 · {proof['tree']}", flush=True)
    report["counts"] = dict(Counter(p["status"] for p in report["packages"]))
    report["base_manifest_sha256"] = sha256(raw).hexdigest()
    with NamedTemporaryFile(dir=output.parent, delete=False) as staged:
        temporary = Path(staged.name)
    try:
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Git 固定提交已核验 {verified}/{len(rows)} · {output}", flush=True)
