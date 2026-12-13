"""Controls for automatic retrieval, source scope and evidence labelling."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from osinsight.agents import LLMConfig
from osinsight.analysis import build_comparison_report, compare_bundles
from osinsight.analysis.project_analysis import module_name
from osinsight.comparison_workflow import rank_candidates
from osinsight.data import KernPrismLoader, ProjectBundle
from osinsight.description_workflow import describe_project, MODEL_OVERVIEW_SOURCE
from osinsight.retrieval import BM25Index
from osinsight.schemas import CallEdge, FunctionInfo, ProjectInfo
from osinsight.verification.source_comparison import describe_implementation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_report_evidence import _check_project
import run_competition_experiments as experiments


def snapshot(key, rows):
    common = dict(project_id=key, commit_sha="revision")
    project = ProjectInfo(**common, project_name=key, architecture="riscv64", language=["C"])
    functions = [
        FunctionInfo(**common, function_id=f"{key}:{i}", function_name=name, file_path=path,
                     start_line=i, end_line=i, code_hash=digest)
        for i, (path, name, digest) in enumerate(rows, 1)
    ]
    return ProjectBundle(project, functions, [], [], [])


class CandidateTests(unittest.TestCase):
    def test_wrapper_does_not_override_kernel_subsystems(self):
        for file, category in (("plic.c", "drivers"), ("vm.c", "memory"), ("common/sched.c", "process"),
                               ("fs.c", "filesystem"), ("trap.c", "interrupts"), ("string.c", "kernel")):
            for prefix in ("", "xv6-riscv-main/", "my-files/app-arch/"):
                self.assertEqual(module_name(prefix + "kernel/" + file), category)

    def test_relocated_names_reserved_before_opposite_calls(self):
        def side(key, path, names):
            result = snapshot(key, [(path, name, key + name) for name in names])
            for fn in result.functions:
                for spelling in ("cpuid", "PLIC_SCLAIM"):
                    result.call_edges.append(CallEdge(project_id=key, commit_sha="revision",
                                                      caller_id=fn.function_id, resolution="unresolved",
                                                      callee=spelling))
            return result
        names = ["plic_claim", "plic_complete"]
        a = side("new", "kernel/arch/plic.c", names)
        b = side("old", "drivers/plic.c", names)
        pairs = build_comparison_report(a, b).function_comparison
        self.assertEqual({(p["new_symbol"], p["historical_symbol"]) for p in pairs}, {(n, n) for n in names})
        single = build_comparison_report(side("new", "kernel/a.c", names[:1]),
                                         side("old", "kernel/b.c", names[1:]))
        self.assertFalse(single.function_comparison)

    def test_dependencies_and_tests_never_displace_project_examples(self):
        rows = [("vendor/util.c", "helper", "a"), ("tests/io.c", "probe", "b"),
                ("kernel/fs.c", "write_block", "c"), ("target/out.rs", "generated", "d")]
        left, right = snapshot("new", rows), snapshot("old", rows)
        report = build_comparison_report(left, right)
        self.assertEqual(report.code_similarity["all_shared_function_hash_count"], 4)
        self.assertEqual(report.code_similarity["shared_function_hash_count"], 1)
        self.assertEqual([p["new_symbol"] for p in report.function_comparison], ["write_block"])
        self.assertEqual(compare_bundles(left, right)["function_similarity"]["shared_count"], 1)
        alone = build_comparison_report(snapshot("a", rows[:1]), snapshot("b", rows[:1]))
        self.assertTrue(alone.code_similarity["auxiliary_only_input"])
        self.assertEqual(alone.code_similarity["shared_function_hash_count"], 0)

    def test_shared_context_cannot_reintroduce_opposite_directions(self):
        from osinsight.analysis.function_context import context_evidence, definition

        def parse(name):
            return definition(f"int {name}(int x, int y) {{ return x < y; }}".encode(), name, ".c")

        self.assertIsNone(context_evidence(parse("deviceBlockRead"), parse("device_block_write")))
        self.assertIsNotNone(context_evidence(parse("deviceBlockRead"), parse("device_block_read")))

    def test_exact_matches_survive_zero_text_score_but_respect_explicit_search(self):
        data = snapshot("incoming", [("kernel/io.c", "start", "x"), ("kernel/io.c", "end", "y"),
                                     ("vendor/io.c", "copy", "z")])
        index = BM25Index([{"project_id": "lexical", "function_hashes": {"z"}},
                           {"project_id": "exact", "function_hashes": {"x", "y"}}])
        ranked, count = rank_candidates(index, data, "lexical")
        self.assertEqual(count, 2)
        self.assertEqual([(hit.document_id, n) for hit, n in ranked], [("exact", 2), ("lexical", 0)])
        ranked, _ = rank_candidates(index, data, "lexical", automatic=False)
        self.assertEqual([hit.document_id for hit, _ in ranked], ["lexical"])
        data.functions[1].parse_status = "partial"
        ranked, count = rank_candidates(index, data, "lexical")
        self.assertEqual((count, ranked[0][1]), (1, 1))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.bundle = snapshot("sample", [("kernel/io.c", "transfer", "x")])
        self.loader = Mock()
        self.loader.catalog.return_value = [{"project_id": "sample", "commit_sha": "revision"}]
        self.loader.load_bundle.return_value = self.bundle
        self.loader.default_source_root.return_value = None
        self.model = Mock()
        self.model.ask.return_value = '{"sentences": [1, 2]}'

    def test_overview_includes_a_source_fact_even_when_model_selects_metadata(self):
        report = describe_project(self.bundle, self.model, indexed_details=True)
        self.assertEqual(report.overview_source, MODEL_OVERVIEW_SOURCE)
        self.assertEqual(report.commit_sha, "revision")
        self.assertIn("transfer", report.overview)
        self.assertIn("待核验", report.overview)
        self.assertEqual(KernPrismLoader.bundle_evidence(self.bundle)[0]["evidence_status"], "needs_review")

    def test_wrong_snapshot_architecture_and_forged_reference_do_not_pass(self):
        report = describe_project(self.bundle, self.model, indexed_details=True)
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            path = Path(temp) / "report.json"
            for changes, message in (({"project_id": "other"}, "项目不匹配"), ({"commit_sha": None}, "缺少"),
                                     ({"commit_sha": "stale"}, "不在当前目录"), ({"architecture": "x86"}, "架构不符")):
                path.write_text(report.model_copy(update=changes).model_dump_json(), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    _check_project("sample", path, self.loader)
            report.evidence[0].evidence_status = "verified"
            path.write_text(report.model_dump_json(), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "待核实"):
                _check_project("sample", path, self.loader, require_verified=True)
            report.evidence[0].symbol = "different"
            path.write_text(report.model_dump_json(), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "引用不匹配"):
                _check_project("sample", path, self.loader)

    def test_experiments_distinguish_model_outage_from_success(self):
        with (patch.object(experiments, "PROJECTS", ("sample",)),
              patch.object(experiments, "MODELS", ("example",)),
              patch.object(LLMConfig, "from_env", return_value=LLMConfig("test", "example")),
              patch.object(experiments.LLMClient, "ask", side_effect=RuntimeError("offline")),
              redirect_stdout(StringIO())):
            row, = experiments.model_runs(self.loader)
        self.assertEqual(row["status"], "fallback")
        self.assertIn("索引自动摘要", row["overview_source"])

    def test_adjacent_copy_loops_require_an_unchanged_exhausted_counter(self):
        fn, = self.bundle.functions
        source = (b"void transfer(char *to, char *from, int count) { char buf[count]; int i;"
                  b"for(i=0; count!=0; count--){ buf[i]=*from++; }"
                  b"for(;count!=0;count--){ *to++=buf[i]; }}")
        observation = describe_implementation(fn, source, [])["copy_observation"]
        self.assertIn("count 已为 0", observation)
        self.assertIn("跳过对 to 的写入", observation)
        for changed in (source.replace(b"for(;", b"count = 5; for(;"),
                        source.replace(b"buf[i]=", b"if (i) break; buf[i]="),
                        source.replace(b"for(;count", b"for(;i")):
            self.assertNotIn("copy_observation", describe_implementation(fn, changed, []))
