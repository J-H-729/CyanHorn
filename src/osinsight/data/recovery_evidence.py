"""Project the results of a recorded dependency audit onto its exact snapshot."""

import json
from pathlib import Path


def dependency_evidence(project_id, commit_sha, manifest_path=None):
    if manifest_path is None:
        # Use the versioned handoff when running from the project checkout.
        if project_id != "2025_nighthawkos":
            return None
        path = Path(__file__).resolve().parents[3] / "handoff/a7.2/04_evidence/nighthawk_dependency_recovery.json"
        if not path.is_file():
            return None
    else:
        path = Path(manifest_path)
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict) or not all(key in record for key in ("project", "commit")):
        raise ValueError("Recovery manifest must identify a project and commit")
    if (record["project"], record["commit"]) != (project_id, commit_sha):
        return None
    try:
        return _recorded_facts(record)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Recovery manifest contains incomplete package or version evidence") from error


def _recorded_facts(record):
    rows = record["packages"]
    registry = [p for p in rows if p.get("source", "").startswith("registry+")]
    restored = [p for p in registry if p["status"] == "restored"]
    local = [p["name"] for p in rows if p["status"] == "missing_local"]
    pins = [p for p in rows if p.get("git_commit")]
    facts = [
        f"恢复清单记录了 {len(registry)} 个注册表依赖，其中 {len(restored)} 个包已恢复，"
        f"覆盖 {sum(p['provenance']['files'] for p in restored)} 个文件。",
        f"锁文件记录了 {len(pins)} 个 Git 依赖的固定提交。恢复时检查的本地仓库中查到 "
        f"{sum(bool(p['local_git_objects']) for p in pins)} 个对应提交对象。",
    ]
    if local:
        facts.append(f"比赛源码仍缺 {len(local)} 个本地包。完整离线构建尚待验证。")
    check = record.get("candidate_check")
    if check and check.get("baseline_only"):
        facts.append(f"本次仅用比赛原提交自检，{check['best_anchor_count']} / {check['anchor_count']} 个版本指纹吻合。"
                     "该提交未收录 lib 目录，开发仓库版本仍待核对。")
    elif check:
        facts.append(f"已核对候选仓库的 {check['commits_checked']} 个提交，最佳匹配为 "
                     f"{check['best_anchor_count']} / {check['anchor_count']} 个版本指纹。"
                     f"全部指纹吻合的候选中有 {len(check['exact_match_lib_trees'])} 种 lib 目录对象。")
    return {"project_id": record["project"], "commit": record["commit"], "facts": facts, "missing_local_packages": local,
            "lock_sha256": record["lock_sha256"]}
