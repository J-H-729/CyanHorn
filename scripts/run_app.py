from __future__ import annotations

import argparse
from functools import lru_cache
from html import escape
import re
import subprocess
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
from flask import Flask, Request, abort, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from osinsight.analysis.snapshot_dashboard import SnapshotDashboard
from osinsight.comparison_workflow import compare_projects
from osinsight.data import KernPrismLoader
from osinsight.description_workflow import describe_project
from zip_project import MAX_ZIP_BYTES, UploadError, prepare_uploaded_project
from local_runtime import ROOT, asset_dirs, find_dataset, inspect_runtime


class AppRequest(Request):
    @property
    def max_content_length(self) -> int | None:
        if self.method == "POST" and self.args.get("view") == "comparison" and self.mimetype == "multipart/form-data":
            return MAX_ZIP_BYTES
        return super().max_content_length


def _markdown_text(value) -> str:
    text = escape(str(value), quote=False).replace("\r", " ").replace("\n", " ")
    return re.sub(r"([\\`*_{}\[\]()#+.!|~-])", r"\\\1", text)


def render_comparison_exports(report: dict) -> dict[str, str]:
    return {
        "html": render_template("comparison_export.html", report=report),
        "md": render_template("comparison.md", report=report, md=_markdown_text),
    }


def render_description_exports(description: dict, project: dict) -> dict[str, str]:
    context = {"description": description, "project": project}
    return {
        "html": render_template("comparison_export.html", **context),
        "md": render_template("description.md", md=_markdown_text, **context),
    }


def create_app(
    history: KernPrismLoader, incoming: KernPrismLoader,
    new_source_repo: Path | None = None, historical_source_repo: Path | None = None,
    *, historical_source_root: Path | None = None, recovery_manifest: Path | None = None,
) -> Flask:
    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    app.request_class = AppRequest
    app.config["MAX_CONTENT_LENGTH"] = 16_384
    historical_source_root = historical_source_root or history.default_source_root()
    def catalog(loader):
        snapshots = {}
        for row in loader.catalog():
            key = row["project_id"], row["commit_sha"]
            try:
                info = loader.project_info(*key).model_dump()
            except FileNotFoundError:
                info = {}
            snapshots[key] = {**row, **info}
        return snapshots

    historical_catalog = catalog(history)
    incoming_catalog = historical_catalog if history is incoming else catalog(incoming)
    app.jinja_env.globals["dataset_version"] = history.format_version.upper()

    @lru_cache(maxsize=3)
    def dashboard(project_id, commit):
        return SnapshotDashboard(history, project_id, commit)

    @app.get("/api/neighborhood")
    def neighborhood():
        key = request.args.get("project"), request.args.get("commit")
        if key not in historical_catalog:
            abort(404)
        index = dashboard(*key)
        focus = request.args.get("focus", type=int)
        if focus is None or not 0 <= focus < len(index.nodes):
            abort(404)
        return index.neighborhood(focus)

    def snapshot(catalog, form_field: str, *, optional: bool = False):
        value = request.form.get(form_field, "")
        if not value and optional:
            return None, None
        project_id, _, commit = value.partition(":")
        if (project_id, commit) not in catalog:
            abort(400, "Select a project snapshot from the list.")
        return project_id, commit

    def comparison_for(loader, project_id, commit, source_repo, old_id, old_commit):
        return compare_projects(
            history, loader, project_id, commit_sha=commit, query=request.form.get("query", "").strip() or None,
            historical_project_id=old_id, historical_commit_sha=old_commit,
            new_source_repo=source_repo, historical_source_repo=historical_source_repo,
            historical_source_root=historical_source_root,
            with_llm=request.form.get("with_llm") == "1",
            recovery_manifest=recovery_manifest,
        )

    @app.errorhandler(RequestEntityTooLarge)
    def request_too_large(error):
        if request.args.get("view") == "comparison":
            return render_template("home.html", mode="comparison", history=historical_catalog.values(),
                                   incoming=incoming_catalog.values(), form={},
                                   error="请选择小于 16 MiB 的 ZIP 压缩包。"), 413
        return error

    @app.route("/", methods=["GET", "POST"])
    def main_page():
        mode = request.args.get("view", "overview")
        if mode not in {"overview", "library", "description", "comparison"}:
            abort(404)
        values = {"mode": mode, "history": historical_catalog.values(), "incoming": incoming_catalog.values(), "form": {}}
        if request.method == "GET":
            project_id, commit = request.args.get("project"), request.args.get("commit")
            if mode == "overview" or (mode == "library" and project_id):
                key = (project_id, commit) if project_id or commit else next(iter(historical_catalog), None)
                if key and key not in historical_catalog:
                    abort(404)
                values["mode"] = "overview"
                if key:
                    values["selected"] = historical_catalog[key]
                    if not values["selected"].get("project_name"):
                        values["error"] = "缺少该快照的项目元数据，请检查本地数据集。"
                    else:
                        index = dashboard(*key)
                        first = index.neighborhood(index.favorites[0]["id"]) if index.favorites else None
                        values.update(stats=index.stats, groups=index.groups, modules=index.modules, matrix=index.matrix,
                                      favorites=index.favorites, graph=first)
            elif mode == "description" and (project_id, commit) in historical_catalog:
                values["form"] = {"project": f"{project_id}:{commit}"}
            return render_template("home.html", **values)
        try:
            values["form"] = request.form
            if mode == "description":
                project_id, commit = snapshot(historical_catalog, "project")
                bundle = history.load_bundle(project_id, commit)
                report = describe_project(
                    bundle, evidence_limit=8,
                    source_repo=historical_source_repo, indexed_details=True,
                    source_root=historical_source_root, recovery_manifest=recovery_manifest,
                )
                values.update(description=report.model_dump(), project=bundle.project.model_dump())
                values["exports"] = render_description_exports(values["description"], values["project"])
            elif mode == "comparison":
                old_id, old_commit = snapshot(historical_catalog, "historical", optional=True)
                upload = request.files.get("source_zip")
                if upload and upload.filename:
                    staging = Path(app.root_path).parent / "data" / "cache" / "uploads"
                    staging.mkdir(parents=True, exist_ok=True)
                    with TemporaryDirectory(prefix="request-", dir=staging) as directory:
                        uploaded, uploaded_repo = prepare_uploaded_project(upload, Path(directory))
                        item = uploaded.catalog()[0]
                        report = comparison_for(uploaded, item["project_id"], item["commit_sha"], uploaded_repo,
                                                old_id, old_commit)
                    values["from_upload"] = True
                else:
                    if not request.form.get("project"):
                        raise UploadError("请选择已导入作品或上传 ZIP 压缩包。")
                    project_id, commit = snapshot(incoming_catalog, "project")
                    report = comparison_for(incoming, project_id, commit, new_source_repo, old_id, old_commit)
                values.update(report=report, exports=render_comparison_exports(report))
            else:
                abort(405)
        except UploadError as error:
            values["error"] = str(error)
            return render_template("home.html", **values), 422
        except (OSError, ValueError, RuntimeError, SubprocessError) as error:
            app.logger.info("Report generation failed: %s", type(error).__name__)
            values["error"] = "生成失败。请检查项目选择、检索关键词或本地模型配置。"
            return render_template("home.html", **values), 422
        return render_template("home.html", **values)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local CyanHorn interface.")
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--assets", type=Path, help="Directory containing local A7.2 data and fixed source snapshots.")
    parser.add_argument("--check", action="store_true", help="Verify local files and services, then exit.")
    parser.add_argument("--strict", action="store_true", help="Require all local checks to pass.")
    parser.add_argument("--new-data-root", type=Path)
    parser.add_argument("--new-source-repo", type=Path)
    historical_source = parser.add_mutually_exclusive_group()
    historical_source.add_argument("--historical-source-repo", type=Path)
    historical_source.add_argument("--historical-source-root", type=Path,
                                   help="Directory containing <project_id>.git source snapshots.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--recovery-manifest", type=Path, help="Use a newer local recovery.json for its exact snapshot.")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    roots = asset_dirs(ROOT, args.assets)
    try:
        history = KernPrismLoader(args.data_root or find_dataset(roots))
        incoming = KernPrismLoader(args.new_data_root) if args.new_data_root else history
        state = inspect_runtime(args, history, roots)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    for ok, name, message in state:
        print(f"[{'OK' if ok else '--'}] {name} · {message}", flush=True)
    if args.strict and not all(ok for ok, _, _ in state):
        parser.exit(1, "本地资源检查未全部通过。\n")
    if args.check:
        return
    app = create_app(history, incoming, args.new_source_repo, args.historical_source_repo,
                     historical_source_root=args.historical_source_root, recovery_manifest=args.recovery_manifest)
    app.jinja_env.globals.update(runtime_checks=state, runtime_ready=all(ok for ok, _, _ in state))
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
