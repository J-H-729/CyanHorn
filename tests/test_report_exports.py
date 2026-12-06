from pathlib import Path
import unittest

from jinja2 import Environment, FileSystemLoader


TEMPLATE_ROOT = Path(__file__).parents[1] / "scripts" / "web" / "templates"


def _report() -> dict:
    evidence = [
        {
            "project_id": "mit_xv6",
            "file_path": "kernel/virtio_disk.c",
            "start_line": 215,
            "end_line": 298,
            "symbol": "virtio_disk_rw",
            "claim": "Function virtio_disk_rw is defined here",
            "evidence_status": "verified",
        },
        {
            "project_id": "2021_oskernel404",
            "file_path": "kernel/virtio_disk.c",
            "start_line": 215,
            "end_line": 298,
            "symbol": "virtio_disk_rw",
            "claim": "Function virtio_disk_rw is defined here",
            "evidence_status": "verified",
        },
    ]
    return {
        "new_project": {"project_id": "mit_xv6", "project_name": "MIT xv6", "commit_sha": "a"},
        "historical_project": {
            "project_id": "2021_oskernel404", "project_name": "OSKernel2021-404", "commit_sha": "b",
        },
        "query": "C",
        "candidates": [],
        "evidence_checks": [{"source_status": "verified"}, {"source_status": "verified"}],
        "comparison": {
            "function_comparison": [{
                "new_symbol": "virtio_disk_rw", "historical_symbol": "virtio_disk_rw",
                "match": "same_code_hash", "verification_status": "verified", "evidence_indices": [0, 1],
            }],
            "evidence": evidence,
            "code_similarity": {"shared_function_hash_count": 1},
            "architecture_comparison": {
                "architecture": {"new": "RISC-V", "historical": "RISC-V", "status": "same"},
                "base_kernel": {"new": "xv6", "historical": "xv6", "status": "same"},
                "language": {"new": ["C"], "historical": ["C"], "status": "same"},
            },
            "module_comparison": [],
            "history_comparison": {
                "new": {"commit_count": 0, "first_commit_date": None, "last_commit_date": None, "insertions": 0, "deletions": 0},
                "historical": {"commit_count": 0, "first_commit_date": None, "last_commit_date": None, "insertions": 0, "deletions": 0},
            },
        },
    }


class ReportExportTests(unittest.TestCase):
    def test_html_and_markdown_keep_project_in_evidence_coordinates(self):
        environment = Environment(loader=FileSystemLoader(TEMPLATE_ROOT))
        report = _report()
        html = environment.get_template("comparison_export.html").render(report=report)
        markdown = environment.get_template("comparison.md").render(
            report=report, md=lambda value: str(value).replace(".", "\\."),
        ).replace("\\", "")
        coordinate = "mit_xv6 · kernel/virtio_disk.c:215–298"
        self.assertIn(coordinate, html)
        self.assertIn(coordinate, markdown)


if __name__ == "__main__":
    unittest.main()
