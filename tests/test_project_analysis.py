import unittest

from osinsight.analysis import compare_bundles, summarize_bundle
from osinsight.data import ProjectBundle
from osinsight.schemas import CallEdge, FunctionInfo, ProjectInfo


def bundle(project_id, functions, commits=None):
    return ProjectBundle(
        project=ProjectInfo(project_id=project_id, project_name=project_id, commit_sha="sha"),
        functions=functions,
        call_edges=[],
        structs=[],
        commits=commits or [],
    )


class ProjectAnalysisTests(unittest.TestCase):
    def test_summary_groups_modules_and_history(self):
        result = summarize_bundle(bundle(
            "old",
            [
                FunctionInfo(project_id="old", commit_sha="sha", function_id="a", function_name="kalloc", file_path="kernel/mm.c", module_path="kernel/mm", start_line=1, end_line=2),
                FunctionInfo(project_id="old", commit_sha="sha", function_id="b", function_name="scheduler", file_path="kernel/proc.c", module_path="kernel/proc", start_line=1, end_line=2),
            ],
            [{"commit_date": "2021-01-01", "insertions": 3, "deletions": 1}],
        ))
        self.assertEqual({row["name"] for row in result["modules"]}, {"memory", "process"})
        self.assertEqual(result["technical_evolution"]["insertions"], 3)

    def test_comparison_marks_project_specific_module_for_review(self):
        left = bundle("old", [FunctionInfo(project_id="old", commit_sha="sha", function_id="a", function_name="kalloc", file_path="mm.c", module_path="mm", start_line=1, end_line=2, code_hash="x")])
        right = bundle("new", [FunctionInfo(project_id="new", commit_sha="sha", function_id="b", function_name="scheduler", file_path="proc.c", module_path="proc", start_line=1, end_line=2, code_hash="y")])
        result = compare_bundles(left, right)
        self.assertEqual(result["potential_novelty"][0]["status"], "needs_review")


if __name__ == "__main__":
    unittest.main()

