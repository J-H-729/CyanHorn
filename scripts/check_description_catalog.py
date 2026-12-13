"""Exercise the description form and its two downloads for every historical snapshot."""

import argparse
from html import unescape
import json
from pathlib import Path
import re

from flask import template_rendered

from osinsight.data import KernPrismLoader
from osinsight.description_workflow import MODEL_OVERVIEW_SOURCE
from run_app import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-verified", action="store_true", help="Fail if any cited definition lacks fixed-source verification.")
    parser.add_argument("--require-model", action="store_true", help="Require model-selected overviews on every snapshot.")
    args = parser.parse_args()
    loader = KernPrismLoader(args.data_root)
    app = create_app(loader, loader)
    args.output.mkdir(parents=True, exist_ok=False)
    results = []

    def capture(sender, template, context: dict, **extra):
        if template.name == "home.html":
            rendered.update(context)

    with app.test_client() as client, template_rendered.connected_to(capture, app):
        for entry in loader.catalog():
            rendered = {}
            key, commit = entry["project_id"], entry["commit_sha"]
            response = client.post("/?view=description", data={"project": f"{key}:{commit}"})
            if response.status_code != 200:
                raise RuntimeError(f"{key}: HTTP {response.status_code}")
            report = rendered["description"]
            if (report["project_id"], report["commit_sha"]) != (key, commit):
                raise ValueError(f"Wrong report snapshot: {key}")
            if args.require_model and report["overview_source"] != MODEL_OVERVIEW_SOURCE:
                raise ValueError(f"Model-backed description required: {key}")
            refs = report["evidence"]
            exports = rendered["exports"]
            if not re.search(r"[\u4e00-\u9fff]", report["overview"]) or not refs or not report["modules"]:
                raise ValueError(f"Incomplete description: {key}")
            if not any(ref["file_path"] in report["overview"] and ref["symbol"] in report["overview"] for ref in refs):
                raise ValueError(f"Missing source example in overview: {key}")
            if args.require_verified and any(ref["evidence_status"] != "verified" for ref in refs):
                raise ValueError(f"Unverified function definitions: {key}")
            for ext in ("html", "md"):
                body = exports[ext]
                plain = unescape(body).replace("\\", "")
                if commit not in plain or any(f"{ref['file_path']}:{ref['start_line']}–{ref['end_line']}" not in plain for ref in refs):
                    raise ValueError(f"Missing source coordinates: {key}.{ext}")
                history = report["development_history"][0]
                if any(change["commit_sha"] not in plain or change["file_path"] not in plain
                       for change in history["milestones"]):
                    raise ValueError(f"Missing historical change: {key}.{ext}")
                (args.output / f"{key}.{ext}").write_text(body, encoding="utf-8")
            (args.output / f"{key}_description.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            row = {"project": key, "commit": commit, "overview_source": report["overview_source"],
                   "references": len(refs), "verified": sum(ref["evidence_status"] == "verified" for ref in refs),
                   "files": len({ref["file_path"] for ref in refs}),
                   "resolved_calls_shown": sum(len(detail.get("resolved_calls", [])) for detail in report["source_details"]),
                   "milestones": len(report["development_history"][0]["milestones"])}
            results.append(row)
            print(key, row["verified"], row["overview_source"], flush=True)
    (args.output / "catalog.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
