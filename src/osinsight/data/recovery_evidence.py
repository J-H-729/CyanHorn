"""Project the results of a recorded dependency audit onto its exact snapshot."""

import json
from importlib.resources import files
from pathlib import Path


_CHECKOUT = Path(__file__).resolve().parents[3]
_LOCAL_USER_TEST = (_CHECKOUT.parent / "CyanHorn-validation" / "reports" /
                    "nighthawk-user-tests-20261211" / "userspace-result.json")


def dependency_evidence(project_id, commit_sha, manifest_path=None):
    if manifest_path is None:
        # Use the versioned handoff when running from the project checkout.
        if project_id != "2025_nighthawkos":
            return None
        path = _CHECKOUT / "handoff/a7.2/04_evidence/nighthawk_dependency_recovery.json"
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
        return _recorded_facts(record, path)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Recovery manifest contains incomplete package or version evidence") from error


def _recorded_facts(record, manifest_path):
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
    checked = [p for p in pins if "git_check" in p]
    if checked:
        verified = [p for p in checked if p["git_check"]["verified"]]
        facts.append(f"按比赛 Cargo.lock 核验 Git 提交和源码树，已通过 {len(verified)}/{len(pins)} 个。")
        if verified:
            facts.append("已核验的依赖：" + "、".join(p["name"] for p in verified) + "。")
        pending = [p["name"] for p in pins if not p.get("git_check", {}).get("verified")]
        if pending:
            facts.append("仍待核验的 Git 依赖：" + "、".join(pending) + "。")
        nested = [p["name"] for p in verified if p["git_check"]["submodules"]]
        if nested:
            facts.append("以下依赖记录了子模块提交，子模块内容仍待获取：" + "、".join(nested) + "。")
    candidates = [p for p in pins if p.get("source_candidates")]
    if candidates:
        total = sum(len(p["source_candidates"]) for p in candidates)
        names = "、".join(p["name"] for p in candidates)
        facts.append(f"历史快照中找到 {total} 份同名同版本的候选源码，涉及 {names} 共 {len(candidates)} 个 Git 依赖。"
                     "候选目录与比赛锁定提交的对应关系仍待核验。")
    if local:
        facts.append(f"比赛提交本身未收录 {len(local)} 个本地包。")
    userspace = None
    if record["project"] == "2025_nighthawkos":
        review = json.loads(files(__package__).joinpath("nighthawk_source_review.json").read_bytes())
        if (review["commit"], review["lock_sha256"]) == (record["commit"], record["lock_sha256"]):
            facts.extend(review["facts"])
            build = json.loads(files(__package__).joinpath("nighthawk_build_check.json").read_bytes())
            if (build["competition_commit"], build["lock_sha256"], build["candidate_commit"]) == (
                    record["commit"], record["lock_sha256"], review["candidates"][0]["commit"]):
                facts.extend(_build_facts(build))
                companion = manifest_path.with_name("userspace-result.json")
                source = companion if companion.is_file() else _LOCAL_USER_TEST
                if source.is_file():
                    try:
                        userspace = _userspace_summary(json.loads(source.read_bytes()), build)
                    except (OSError, ValueError, KeyError, AttributeError, TypeError):
                        facts.append("用户态实测文件读取失败或记录不完整，暂时无法展示该组统计。")
    check = record.get("candidate_check")
    if check and check.get("baseline_only"):
        facts.append(f"本次仅用比赛原提交自检，{check['best_anchor_count']} / {check['anchor_count']} 个版本指纹吻合。"
                     "该提交未收录 lib 目录。")
    elif check:
        facts.append(f"已核对候选仓库的 {check['commits_checked']} 个提交，最佳匹配为 "
                     f"{check['best_anchor_count']} / {check['anchor_count']} 个版本指纹。"
                     f"全部指纹吻合的候选中有 {len(check['exact_match_lib_trees'])} 种 lib 目录对象。")
    if archive := record.get("archive_check"):
        checks = list(archive["anchors"].values())
        facts.append(f"源码 ZIP 中有 {sum(a['content_matches'] for a in checks)} / {len(checks)} 项内容与比赛快照一致，"
                     f"可核对为相同 Git 对象的有 {sum(a['object_matches'] for a in checks)} 项。"
                     f"找到 {len(archive['matching_local_names'])} 个清单与库入口相符的候选本地包。")
        if archive.get("candidate_lib"):
            facts.append("候选 lib 源码已单独保存在 candidate-lib.zip，比赛版本归属待原始发布或构建记录确认。")
        if candidates := archive.get("vendor_candidates"):
            archives = {p["checksum"] for p in restored if p["provenance"].get("kind") == "registry_archive"}
            pending = sum(p.get("declared_checksum") not in archives for p in candidates)
            status = f"其中 {pending} 个仍待原始 .crate 归档确认。" if pending else "均已取得匹配的原始 .crate 归档。"
            facts.append(f"另有 {len(candidates)} 个注册表包通过了 ZIP 自带的逐文件校验。{status}")
    result = {"project_id": record["project"], "commit": record["commit"], "facts": facts,
              "missing_local_packages": local, "lock_sha256": record["lock_sha256"]}
    if userspace:
        result["userspace"] = userspace
    return result


def _userspace_summary(run, build):
    if (run.get("competition_commit"), run.get("candidate_commit")) != (
            build["competition_commit"], build["candidate_commit"]):
        return None
    rv = build["results"]["riscv64"]
    adapted = build.get("loongarch_virt_adaptation", {})
    original_la = build.get("loongarch_qemu", {}).get("elf", {}).get("sha256")
    targets = []
    if rv["kernel"] == "built":
        targets.append(("riscv64", "RISC-V 默认配置候选内核", rv["elf"]["sha256"]))
    if original_la and original_la == adapted.get("original_kernel_sha256"):
        targets.append(("loongarch64", "LoongArch QEMU 适配版", adapted.get("kernel_sha256")))
    rows = []
    for arch, label, digest in targets:
        profile = run["profiles"].get(arch)
        if not digest or not profile or profile["kernel_sha256"] != digest:
            continue
        markers = profile["basic_markers"]
        codes = profile["basic_exit_codes"]
        verdicts = profile["busybox_verdicts"]
        machine = profile["uname_machine"]
        missing = [name for name, m in markers.items() if not (m["started"] and m["ended"])]
        rows.append({
            "label": label, "basic_script": f"{len(markers) - len(missing)}/{len(markers)}",
            "basic_zero": f"{sum(code == 0 for code in codes.values())}/{len(codes)}",
            "busybox": f"{sum(v['status'] == 'success' for v in verdicts)}/{len(verdicts)}",
            "basic_incomplete": missing, "busybox_failed": [v["command"] for v in verdicts if v["status"] == "fail"],
            "busybox_unreported": profile["busybox_unreported"], "machine": machine,
            "wrong_machine": arch == "loongarch64" and "riscv" in machine.lower().replace("-", ""),
        })
    if rows:
        return {"repository": run["suite_repository"], "commit": run["suite_commit"], "rows": rows}


def _build_facts(build):
    results = build["results"]
    labels = {"riscv64": "RISC-V", "loongarch64": "LoongArch"}
    linked = [label for arch, label in labels.items() if results[arch].get("lwext4_relocatable")]
    if linked:
        yield (f"{build['verification_date']} 候选构建检查使用 {build['linker']}，"
               f"{'、'.join(linked)} 的 lwext4 静态库已分别链接成可重定位 ELF。")

    profiles = [(f"{label} 默认配置", results[arch]) for arch, label in labels.items()]
    if "loongarch_qemu" in build:
        profiles.append(("LoongArch QEMU 配置", build["loongarch_qemu"]))
    board = results["loongarch64"]
    board_input_failed = (board["kernel"] == "failed" and board.get("board_dtb_sha256") is None
                          and build["board_dtb"] in board["reason"].replace("\\", "/"))
    for label, row in profiles:
        if row["kernel"] == "built":
            yield (f"{label}已用 {build['toolchain']} 离线编译通过，"
                   f"生成内核 {row['artifact']}，ELF 入口为 {row['elf']['entry']}。")
        elif row is board and board_input_failed:
            yield (f"{label}的内核构建失败。{build['board_dtb_reference']} 引用的 "
                   f"{build['board_dtb']} 在候选输入中缺失。")
        elif row["kernel"] == "failed":
            stage = "内核" if row.get("stage") == "kernel" else "用户程序"
            yield f"{label}的{stage}构建失败。{row['reason']}"
        elif row["kernel"] == "blocked_toolchain":
            yield f"{label}缺少构建工具，未开始编译。{row['reason']}"
    if not board_input_failed and board.get("board_dtb_sha256") is None:
        yield (f"默认 LoongArch 板卡配置在 {build['board_dtb_reference']} 引用 "
               f"{build['board_dtb']}，本次候选输入未包含该文件。")
    if any(row["kernel"] == "built" for _, row in profiles):
        yield "已核验生成内核的 ELF 目标架构、可执行类型及入口所在的可执行段。"
    for label, row in profiles:
        boot = row.get("boot_check")
        if boot and row.get("elf", {}).get("sha256") == boot["kernel_sha256"]:
            yield f"{label}在 {boot['qemu_version']} 的启动验证结果：{boot['summary']}"
    adaptation = build.get("loongarch_virt_adaptation")
    if (adaptation and adaptation["original_kernel_sha256"] == build.get("loongarch_qemu", {}).get("elf", {}).get("sha256")
            and adaptation["boot_status"] == "user_prompt"):
        yield (f"LoongArch QEMU 适配版使用独立补丁重新编译，在 {adaptation['qemu_version']} "
               "挂载了测试盘并进入用户命令提示符。")
        if adaptation.get("cd_proc_verified"):
            yield "串口交互复验中，适配版执行了 cd /proc，随后显示 /proc 目录提示符。"
