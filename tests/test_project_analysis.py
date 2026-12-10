import unittest

from osinsight.analysis import build_comparison_report, compare_bundles, summarize_bundle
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

    def test_deep_comparison_distinguishes_hash_matches_from_review_candidates(self):
        def project(project_id, allocator_hash, architecture):
            functions = [
                FunctionInfo(
                    project_id=project_id, commit_sha="sha", function_id=symbol,
                    function_name=symbol, file_path="kernel/mm.c", start_line=line,
                    end_line=line + 3, code_hash=code_hash, parse_status=status,
                )
                for symbol, line, code_hash, status in (
                    ("clear_page", 4, "clear-hash", "ok"),
                    ("alloc_page", 10, allocator_hash, "ok"),
                    ("partial_function", 20, "ignored-hash", "partial"),
                )
            ]
            return ProjectBundle(
                project=ProjectInfo(
                    project_id=project_id, project_name=project_id, commit_sha="sha", architecture=architecture,
                ),
                functions=functions,
                call_edges=[CallEdge(project_id=project_id, commit_sha="sha", caller_id="alloc_page",
                                     callee_id="clear_page", resolution="resolved")],
                structs=[],
                commits=[],
            )

        new = project("new", "new-hash", "RISC-V / LoongArch")
        old = project("old", "old-hash", "RISC-V64 / LoongArch64")
        report = build_comparison_report(new, old)
        self.assertEqual(report.architecture_comparison["base_kernel"]["status"], "insufficient_evidence")
        self.assertEqual(report.architecture_comparison["architecture"]["status"], "same_families_width_unspecified")
        self.assertEqual(report.module_comparison[0]["status"], "shared")
        self.assertEqual(report.code_similarity["shared_function_hash_count"], 1)
        exact, candidate = report.function_comparison
        self.assertEqual(exact["match"], "same_code_hash")
        self.assertEqual(candidate["status"], "needs_review")
        self.assertEqual(candidate["shared_resolved_callee_names"], ["clear_page"])
        references = [report.evidence[index] for index in candidate["evidence_indices"]]
        self.assertEqual([(ref.project_id, ref.file_path, ref.start_line) for ref in references],
                         [("new", "kernel/mm.c", 10), ("old", "kernel/mm.c", 10)])

    def test_summary_includes_build_context(self):
        item = bundle("build", [])
        item = ProjectBundle(
            project=item.project,
            functions=item.functions,
            call_edges=item.call_edges,
            structs=item.structs,
            commits=item.commits,
            build_coverage={"status": "exported"},
            build_evidence=[{"context_id": "source-static"}],
            context_calls=[{"resolution": "resolved_external", "activation": "active"}],
        )
        result = summarize_bundle(item)
        self.assertEqual(result["build_context"]["status"], "exported")
        self.assertEqual(result["build_context"]["resolution_counts"], {"resolved_external": 1})

    def test_ambiguous_call_patterns_do_not_pair(self):
        def indexed(key, symbols):
            item = bundle(key, [FunctionInfo(project_id=key, commit_sha="sha", function_id=name, function_name=name,
                                             file_path="kernel/process.rs", start_line=i+1, end_line=i+1)
                                for i, name in enumerate(symbols)])
            for name in symbols:
                item.call_edges.extend(CallEdge(project_id=key, commit_sha="sha", caller_id=name,
                                                callee=callee, resolution="unresolved")
                                       for callee in ("mm.remap_range", "vm.flush_pt"))
            return item
        new = indexed("new", ["prepare"])
        one = build_comparison_report(new, indexed("old", ["finish"]))
        self.assertEqual(one.function_comparison[0]["match"], "similar_calls")
        tied = build_comparison_report(new, indexed("old", ["finish", "cleanup"]))
        self.assertFalse(tied.function_comparison)

    def test_history_samples_source_changes_and_ignores_vendor(self):
        rows = [{"commit_sha": str(i), "commit_date": f"2021-01-0{i}", "diff_status": "available",
                 "changed_files": [{"file_path": "vendor/lib.c", "insertions": 500, "deletions": 4},
                                   {"file_path": "kernel/mm.c", "insertions": i, "deletions": 1}]} for i in (5, 4, 3, 2, 1)]
        history = summarize_bundle(bundle("old", [], rows))["technical_evolution"]
        self.assertEqual([row["commit_sha"] for row in history["milestones"]], ["1", "3", "5"])
        self.assertTrue(all(row["file_path"] == "kernel/mm.c" for row in history["milestones"]))


if __name__ == "__main__":
    unittest.main()

