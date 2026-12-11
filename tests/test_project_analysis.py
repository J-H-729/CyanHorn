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
    def test_partial_integer_comparison_preserves_type_and_expression_position(self):
        from osinsight.analysis.function_context import definition
        from osinsight.analysis.function_parts import part_evidence

        def parse(name, body, typ="unsigned"):
            return definition(f"{typ} {name}({typ} x) {{ {body} }}".encode(), name, ".c")

        caller = parse("encode", "return tag(x) + 2;")
        peer = parse("encode", "return (x & 7u) + 2;")
        helper = parse("tag", "return x & 7u;")
        self.assertIn("x & 7u", part_evidence(caller, peer, helper, extracted=True))
        for wrong_helper in (None, parse("tag", "return x & 7u;", typ="int"),
                             parse("tag", "log_sample(); return x & 7u;"),
                             parse("tag", "return x & 7;")):
            self.assertIsNone(part_evidence(caller, peer, wrong_helper, extracted=True))
        for wrong_body in ("return 2 + (x & 7u);", "return (x & 7u) - 2;", "return 2; /* x & 7u */"):
            self.assertIsNone(part_evidence(caller, parse("encode", wrong_body), helper, extracted=True))

    def test_context_pair_requires_unambiguous_names_and_verified_source_on_both_sides(self):
        from osinsight.analysis.function_context import source_context_pairs

        def fn(symbol):
            return FunctionInfo(project_id="test", commit_sha="sha", function_id=symbol, function_name=symbol,
                                file_path="kernel/io.c", start_line=1, end_line=5)

        def source(fn):
            return f"int {fn.function_name}(int x, int y) {{ return x < y; }}".encode()

        left = [fn("queue_ready")]
        right = [fn("dev_queue_ready")]
        self.assertEqual(list(source_context_pairs(left, right, source, source, 1)), [(left[0], right[0])])
        self.assertFalse(list(source_context_pairs(left, right, source, lambda fn: None, 1)))
        self.assertFalse(list(source_context_pairs(left, right + [fn("uart_queue_ready")], source, source, 1)))
        other_body = lambda fn: source(fn).replace(b"x < y", b"y < x /* return x < y; */")
        self.assertFalse(list(source_context_pairs(left, right, source, other_body, 1)))
        other_arity = lambda fn: source(fn).replace(b"int x, int y", b"int *x, int y")
        self.assertFalse(list(source_context_pairs(left, right, source, other_arity, 1)))

    def test_paired_instrumentation_is_not_two_independent_call_clues(self):
        from osinsight.analysis.project_comparison import _only_boundary_calls
        self.assertTrue(_only_boundary_calls({"enter_span", "exit_span"}))
        self.assertTrue(_only_boundary_calls({"trace_start", "trace_stop"}))
        self.assertFalse(_only_boundary_calls({"enter_span", "exit_syscall"}))
        self.assertFalse(_only_boundary_calls({"enter_span", "exit_span", "map_region"}))

    def test_serial_evidence_follows_the_character_value(self):
        from osinsight.analysis.function_context import context_evidence, definition

        def sender(body):
            return definition(f"void uart_putc(int c) {{ {body} }}".encode(), "uart_putc", ".c")

        target = definition(b"void serial_send(char ch) { sbi_console_putchar(ch); }", "serial_send", ".c")
        self.assertIn("THR", context_evidence(sender("WriteReg(THR, c);"), target))
        for body in ("WriteReg(IER, c);", "WriteReg(THR, 7);", "c = 7; WriteReg(THR, c);",
                     'log("WriteReg(THR, c);");', "/* WriteReg(THR, c); */",
                     "int *p = (int*)(base + UART_REG_TXFIFO); ++p; writel(c, p);"):
            with self.subTest(body=body):
                self.assertIsNone(context_evidence(sender(body), target))
        receiver = definition(b"int serial_getc(void) { return ReadReg(RHR); }", "serial_getc", ".c")
        self.assertIsNone(context_evidence(receiver, target))
        for body in ("return sbi_console_getchar();", 'return sbi_console_getchar("ignored");',
                     "sbi_console_getchar(); return 0;"):
            other = definition(f"int uart_recv(void) {{ {body} }}".encode(), "uart_recv", ".c")
            self.assertEqual(bool(context_evidence(other, receiver)), body == "return sbi_console_getchar();")

    def test_generic_names_require_support_from_both_definitions(self):
        from osinsight.analysis.function_context import definition, generic_name_evidence

        def rust(source):
            return definition(source.encode(), "default", ".rs")

        left = rust("fn default() -> bool { false }")
        self.assertTrue(generic_name_evidence(left, rust("fn default() -> bool { true }")))
        for other in (None, rust("fn default() -> i32 { 1 }"), rust("fn default() { true; }"),
                      rust("fn default() -> bool { trace(); true }")):
            self.assertIsNone(generic_name_evidence(left, other))

    def test_relocated_file_requires_unique_paths_and_multiple_symbols(self):
        def project(key, paths):
            return bundle(key, [
                FunctionInfo(project_id=key, commit_sha="sha", function_id=f"{path}:{symbol}",
                             function_name=symbol, file_path=path, start_line=i, end_line=i,
                             code_hash=f"{key}:{path}:{symbol}")
                for path, symbols in paths.items() for i, symbol in enumerate(symbols, 1)])

        names = ("cancel_alarm", "arm_alarm")
        new = project("new", {"core/alarms.rs": names})
        old = project("old", {"devices/alarms.rs": names})
        pairs = build_comparison_report(new, old).function_comparison
        self.assertEqual({p["new_symbol"] for p in pairs}, set(names))
        self.assertTrue(all(p["match"] == "same_name_relocated_file" for p in pairs))
        for paths in ({"devices/alarms.rs": names[:1]},
                      {"devices/alarms.rs": names, "tools/alarms.rs": names}):
            self.assertFalse(build_comparison_report(new, project("old", paths)).function_comparison)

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

    def test_automatic_query_finds_renamed_code_by_its_calls(self):
        from osinsight.comparison_workflow import _comparison_query
        from osinsight.retrieval import BM25Index

        names = ["shared_handler", "dispatch_signal", "flush_signal_frame"]
        docs = [{"project_id": "other", "language": "Rust", "function_names": ["shared_handler", "vendor_only"]},
                {"project_id": "origin", "language": "Rust", "function_names": names}]
        index = BM25Index(docs)
        functions = [FunctionInfo(project_id="new", commit_sha="sha", function_id=key, function_name=name,
                                  file_path=path, start_line=1, end_line=5)
                     for key, name, path in [("main", "renamed", "kernel/task.rs"),
                                             ("dep", "vendor_only", "vendor/dep.rs")]]
        new = bundle("new", functions)
        new.call_edges.extend(CallEdge(project_id="new", commit_sha="sha", caller_id="main",
                                       callee=name, resolution="unresolved")
                              for name in ("signals::dispatch_signal", "frame.flush_signal_frame", "shared_handler"))
        base = _comparison_query(new)
        query = _comparison_query(new, index)
        self.assertEqual(query.removeprefix(base).split(), ["flush_signal_frame", "dispatch_signal"])
        self.assertEqual(index.search(query)[0].document_id, "origin")

    def test_history_samples_source_changes_and_ignores_vendor(self):
        rows = [{"commit_sha": str(i), "commit_date": f"2021-01-0{i}", "diff_status": "available",
                 "changed_files": [{"file_path": "vendor/lib.c", "insertions": 500, "deletions": 4},
                                   {"file_path": "kernel/mm.c", "insertions": i, "deletions": 1}]} for i in (5, 4, 3, 2, 1)]
        history = summarize_bundle(bundle("old", [], rows))["technical_evolution"]
        self.assertEqual([row["commit_sha"] for row in history["milestones"]], ["1", "3", "5"])
        self.assertTrue(all(row["file_path"] == "kernel/mm.c" for row in history["milestones"]))


if __name__ == "__main__":
    unittest.main()

