from __future__ import annotations

import argparse
from html import escape
import re
from pathlib import Path

from flask import Flask, abort, render_template, request

from osinsight.agents import LLMClient, LLMConfig
from osinsight.analysis import summarize_bundle
from osinsight.comparison_workflow import compare_projects
from osinsight.data import KernPrismLoader
from osinsight.description_workflow import describe_project


def _markdown_text(value) -> str:
    text = escape(str(value), quote=False).replace("\r", " ").replace("\n", " ")
    return re.sub(r"([\\`*_{}\[\]()#+.!|~-])", r"\\\1", text)


def create_app(
    history: KernPrismLoader, incoming: KernPrismLoader,
    new_source_repo: Path | None = None, historical_source_repo: Path | None = None,
) -> Flask:
    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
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

    @app.route("/", methods=["GET", "POST"])
    def main_page():
        mode = request.args.get("view", "library")
        if mode not in {"library", "description", "comparison"}:
            abort(404)
        values = {"mode": mode, "history": historical_catalog.values(), "incoming": incoming_catalog.values()}
        if request.method == "GET":
            project_id, commit = request.args.get("project"), request.args.get("commit")
            if mode == "library" and project_id:
                if (project_id, commit) not in historical_catalog:
                    abort(404)
                values["details"] = summarize_bundle(history.load_bundle(project_id, commit))
            return render_template("home.html", **values)
        try:
            if mode == "description":
                project_id, commit = snapshot(historical_catalog, "project")
                bundle = history.load_bundle(project_id, commit)
                report = describe_project(
                    bundle, LLMClient(LLMConfig.from_env()), evidence_limit=8,
                    source_repo=historical_source_repo, indexed_details=True,
                )
                values.update(description=report.model_dump(), project=bundle.project.model_dump())
            elif mode == "comparison":
                project_id, commit = snapshot(incoming_catalog, "project")
                old_id, old_commit = snapshot(historical_catalog, "historical", optional=True)
                report = compare_projects(
                    history, incoming, project_id, commit_sha=commit, query=request.form.get("query", "").strip() or None,
                    historical_project_id=old_id, historical_commit_sha=old_commit,
                    new_source_repo=new_source_repo, historical_source_repo=historical_source_repo,
                )
                values.update(report=report, exports={
                    "html": render_template("comparison_export.html", report=report),
                    "md": render_template("comparison.md", report=report, md=_markdown_text),
                })
            else:
                abort(405)
        except (OSError, ValueError, RuntimeError) as error:
            app.logger.info("Report generation failed: %s", type(error).__name__)
            values["error"] = True
            return render_template("home.html", **values), 422
        return render_template("home.html", **values)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local CyanHorn interface.")
    parser.add_argument("--data-root", type=Path, default=Path("kernprism_a7_2_data"))
    parser.add_argument("--new-data-root", type=Path)
    parser.add_argument("--new-source-repo", type=Path)
    parser.add_argument("--historical-source-repo", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    history = KernPrismLoader(args.data_root)
    incoming = KernPrismLoader(args.new_data_root) if args.new_data_root else history
    app = create_app(history, incoming, args.new_source_repo, args.historical_source_repo)
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
