from __future__ import annotations

import argparse
from html import escape
import re
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from flask import Flask, Request, abort, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from osinsight.agents import LLMClient, LLMConfig
from osinsight.analysis import group_build_contexts, summarize_bundle
from osinsight.comparison_workflow import compare_projects
from osinsight.data import KernPrismLoader
from osinsight.description_workflow import describe_project
from zip_project import MAX_ZIP_BYTES, UploadError, prepare_uploaded_project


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


def create_app(
    history: KernPrismLoader, incoming: KernPrismLoader,
    new_source_repo: Path | None = None, historical_source_repo: Path | None = None,
    *, historical_source_root: Path | None = None,
) -> Flask:
    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    app.request_class = AppRequest
    app.config["MAX_CONTENT_LENGTH"] = 16_384
    historical_catalog = {(row["project_id"], row["commit_sha"]): row for row in history.catalog()}
    incoming_catalog = {(row["project_id"], row["commit_sha"]): row for row in incoming.catalog()}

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
        mode = request.args.get("view", "library")
        if mode not in {"library", "description", "comparison"}:
            abort(404)
        values = {"mode": mode, "history": historical_catalog.values(), "incoming": incoming_catalog.values(), "form": {}}
        if request.method == "GET":
            project_id, commit = request.args.get("project"), request.args.get("commit")
            if mode == "library" and project_id:
                if (project_id, commit) not in historical_catalog:
                    abort(404)
                bundle = history.load_bundle(project_id, commit)
                contexts = group_build_contexts(bundle)
                requested = request.args.get("context")
                values["details"] = summarize_bundle(bundle)
                values["build_contexts"] = contexts
                values["selected_context"] = next(
                    (context for context in contexts if context["id"] == requested),
                    contexts[0] if contexts else None,
                )
            return render_template("home.html", **values)
        try:
            values["form"] = request.form
            if mode == "description":
                project_id, commit = snapshot(historical_catalog, "project")
                bundle = history.load_bundle(project_id, commit)
                report = describe_project(
                    bundle, LLMClient(LLMConfig.from_env()), evidence_limit=8,
                    source_repo=historical_source_repo, indexed_details=True,
                    source_root=historical_source_root,
                )
                values.update(description=report.model_dump(), project=bundle.project.model_dump())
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
    parser.add_argument("--data-root", type=Path, default=Path("kernprism_a7_2_data"))
    parser.add_argument("--new-data-root", type=Path)
    parser.add_argument("--new-source-repo", type=Path)
    historical_source = parser.add_mutually_exclusive_group()
    historical_source.add_argument("--historical-source-repo", type=Path)
    historical_source.add_argument("--historical-source-root", type=Path,
                                   help="Directory containing <project_id>.git source snapshots.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    history = KernPrismLoader(args.data_root)
    incoming = KernPrismLoader(args.new_data_root) if args.new_data_root else history
    app = create_app(history, incoming, args.new_source_repo, args.historical_source_repo,
                     historical_source_root=args.historical_source_root)
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
