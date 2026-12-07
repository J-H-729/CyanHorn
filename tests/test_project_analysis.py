from dataclasses import replace
import unittest

from osinsight.analysis import build_comparison_report, compare_bundles, group_build_contexts, summarize_bundle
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

    def test_summary_counts_each_site_and_deduplicates_resolved_internal_edges(self):
        calls = [
            CallEdge(project_id="demo", commit_sha="sha", caller_id=caller, callee_id=callee,
                     resolution=resolution, start_line=line)
            for line, (caller, callee, resolution) in enumerate((
                ("a", "b", "resolved"),
                ("a", "b", "resolved"),
                ("b", "a", "resolved"),
                ("a", None, "resolved_external"),
                ("a", None, "ambiguous"),
                ("a", None, "unresolved"),
            ), start=1)
        ]
        item = replace(bundle("demo", []), call_edges=calls)
        call_graph = summarize_bundle(item)["call_graph"]
        self.assertEqual(call_graph["call_site_count"], 6)
        self.assertEqual(call_graph["internal_edge_count"], 2)
        self.assertEqual(call_graph["resolution_counts"], {
            "resolved": 3, "resolved_external": 1, "ambiguous": 1, "unresolved": 1,
        })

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

    def test_build_contexts_group_the_same_call_separately_by_configuration(self):
        source_call = {"file_path": "memstream.c", "start_line": 39, "callee": "free"}
        shipped = {
            "activation": "active", "resolution": "resolved_external", "source_call": source_call,
            "evidence": {
                "context_id": "shipped-static", "target": "entry-static.exe", "artifact_kind": "shipped_elf",
                "binding": {"scope": "external", "target": "musl::free"},
            },
        }
        rebuild = {
            "activation": "unknown", "resolution": "unresolved", "source_call": source_call,
            "evidence": {"context_id": "source-static", "target": "entry-static.exe", "artifact_kind": "source_build"},
        }
        item = replace(bundle("build", []), context_calls=[rebuild, shipped])

        shipped_context, rebuild_context = group_build_contexts(item)

        self.assertEqual(shipped_context["id"], "shipped-static")
        self.assertEqual(shipped_context["activation_counts"], {"active": 1})
        self.assertEqual(shipped_context["verified_bindings"], 1)
        self.assertEqual(shipped_context["calls"], [shipped])
        self.assertEqual(rebuild_context["id"], "source-static")
        self.assertEqual(rebuild_context["activation_counts"], {"unknown": 1})
        self.assertEqual(rebuild_context["verified_bindings"], 0)
        self.assertEqual(rebuild_context["calls"], [rebuild])
        self.assertEqual(group_build_contexts(bundle("no-evidence", [])), [])


if __name__ == "__main__":
    unittest.main()

