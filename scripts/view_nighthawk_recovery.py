"""Open the local CyanHorn description page using the latest NightHawkOS recovery report."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from osinsight.data import KernPrismLoader
from osinsight.data.recovery_evidence import dependency_evidence
from nighthawk_git_sources import check_locked_sources
from run_app import create_app


PROJECT = "2025_nighthawkos"
COMMIT = "db76d0767aaf6697364aab7508b4593bce2b345b"


def dataset_for_report(checkout, validation):
    restored = checkout / "data/cache/nighthawk-view/a7.2"
    for directory in (checkout / "kernprism_a7_2_data", validation / "kernprism_a7_2_data", restored):
        try:
            loader = KernPrismLoader(directory)
            if loader.format_version == "a7.2" and any(
                row.get("project_id") == PROJECT and row.get("commit_sha") == COMMIT for row in loader.catalog()
            ):
                loader.project_info(PROJECT, COMMIT)
                return loader
        except (FileNotFoundError, PermissionError):
            continue

    archive = checkout / "KernPrism_A7_2_public_analysis.zip"
    handoff = checkout / "handoff/a7.2"
    checksum = (handoff / "04_evidence" / (archive.name + ".sha256")).read_text(encoding="ascii").split()[0]
    print(f"正在从本地发布包校验并恢复项目数据到 {restored}", flush=True)
    subprocess.run([sys.executable, str(handoff / "restore_dataset.py"), "--archive", str(archive),
                    "--sha256", checksum, "--output", str(restored)], check=True)
    return KernPrismLoader(restored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-git", action="store_true", help="Fetch and verify the exact Git commits from Cargo.lock.")
    args = parser.parse_args()
    checkout = Path(__file__).resolve().parents[1]
    validation = checkout.parent / "CyanHorn-validation"
    manifest = validation / "reports/nighthawk-registry-complete/recovery.json"
    sources = validation / "KernPrism_A7_2_Source_Snapshots/repos"
    combined = manifest.with_name("recovery-with-git.json")
    if args.verify_git:
        check_locked_sources(sources / (PROJECT + ".git"), manifest, combined, PROJECT, COMMIT)
    if combined.is_file() and json.loads(combined.read_bytes()).get("base_manifest_sha256") == sha256(manifest.read_bytes()).hexdigest():
        manifest = combined
    evidence = dependency_evidence(PROJECT, COMMIT, manifest)
    if evidence is None:
        raise ValueError(f"恢复清单与比赛提交 {COMMIT} 不匹配：{manifest}")
    history = dataset_for_report(checkout, validation)
    app = create_app(history, history, historical_source_root=sources, recovery_manifest=manifest)
    print(f"数据目录：{history.data_root}\n{evidence['facts'][0]}", flush=True)
    print(f"http://127.0.0.1:8001/?view=description&project={PROJECT}&commit={COMMIT}", flush=True)
    app.run(host="127.0.0.1", port=8001, debug=False)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"启动失败：{error}")
