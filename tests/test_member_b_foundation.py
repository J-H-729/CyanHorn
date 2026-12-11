from hashlib import sha256
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from osinsight.analysis import build_comparison_report
from osinsight.data import ProjectBundle
from osinsight.retrieval import BM25Index
from osinsight.schemas import CallEdge, EvidenceRef, FunctionInfo, ProjectInfo
from osinsight.verification import EvidenceValidator, ReportEvidenceValidator, verify_comparison


class MemberBFoundationTests(unittest.TestCase):
    def test_declared_return_uses_the_c_declarator_before_the_name(self):
        from osinsight.verification.source_comparison import describe_implementation

        fn = FunctionInfo(project_id="p", commit_sha="sha", function_id="paint", function_name="paint",
                          file_path="kernel/image.c", start_line=1, end_line=1)
        for source, expected in ((b"void *paint(void *dst) { return dst; }", "void *"),
                                 (b"static void paint(void *dst) {}", "void"),
                                 (b"static int (*paint(void))(void) { return 0; }", None),
                                 (b"callback paint(void *dst) { return 0; }", None)):
            with self.subTest(source=source):
                self.assertEqual(describe_implementation(fn, source, []).get("declared_return"), expected)

    def test_call_order_requires_straight_line_code_and_matching_index(self):
        from osinsight.verification.source_comparison import describe_implementation

        def order(body, spellings):
            fn = FunctionInfo(project_id="proj", commit_sha="sha", function_id="work", function_name="work",
                              file_path="device.c", start_line=1, end_line=1)
            edges = [CallEdge(project_id="proj", commit_sha="sha", caller_id="work", callee=name,
                              resolution="unresolved", start_line=1) for name in spellings]
            return describe_implementation(fn, b"void work(void) {" + body + b"}", edges).get("call_order")

        self.assertEqual(order(b"prefetch(); release();", ["release", "prefetch"]), ["prefetch", "release"])
        self.assertIsNone(order(b"if (ready) prefetch(); release();", ["prefetch", "release"]))
        self.assertIsNone(order(b"prefetch(); release();", ["prefetch"]))

    def test_implementation_findings_require_both_fixed_sources(self):
        def sample(project, path, source, callee):
            commit = "1" * 40
            function = FunctionInfo(project_id=project, commit_sha=commit, function_id=project + "-entry",
                                    function_name="emit", file_path=path, start_line=1, end_line=3,
                                    start_byte=0, end_byte=len(source), code_hash=sha256(source).hexdigest())
            call = CallEdge(project_id=project, commit_sha=commit, caller_id=function.function_id,
                            callee=callee, resolution="unresolved", start_line=2)
            return ProjectBundle(ProjectInfo(project_id=project, project_name=project, commit_sha=commit),
                                 [function], [call], [], [])

        left_bytes = b"int emit(int x) {\n return dispatch(x);\n}"
        right_bytes = b"async fn emit() {\n sink.flush(context.get()).await;\n}"
        left = sample("new", "kernel/lib.c", left_bytes, "dispatch")
        right = sample("old", "kernel/lib.rs", right_bytes, "sink.flush")
        report = build_comparison_report(left, right)
        with patch.object(ReportEvidenceValidator, "_blob", side_effect=[left_bytes, right_bytes]):
            checked, _ = verify_comparison(report, ReportEvidenceValidator(left), ReportEvidenceValidator(right))
        pair = checked.function_comparison[0]
        self.assertEqual(pair["verification_status"], "needs_review")
        left_detail, right_detail = pair["implementation_comparison"]
        self.assertIn("dispatch", left_detail["summary"])
        self.assertIn("sink.flush", right_detail["summary"])
        self.assertEqual(right_detail["examples"][0]["line"], 2)
        for unavailable in (None, b"stale content"):
            with self.subTest(unavailable=unavailable), patch.object(
                ReportEvidenceValidator, "_blob", side_effect=[left_bytes, unavailable]
            ):
                updated, _ = verify_comparison(checked, ReportEvidenceValidator(left), ReportEvidenceValidator(right))
                self.assertNotIn("implementation_comparison", updated.function_comparison[0])

    def test_bm25_ranks_matching_project(self):
        index = BM25Index([
            {"project_id": "memory", "modules": ["physical page allocator", "kalloc"]},
            {"project_id": "filesystem", "modules": ["inode", "directory"]},
        ])
        self.assertEqual(index.search("physical page kalloc", limit=1)[0].document_id, "memory")

    def test_evidence_validator_checks_line_range(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "kernel.c").write_text("int main()\n{}\n", encoding="utf-8")
            evidence = EvidenceRef(
                project_id="demo", file_path="kernel.c", start_line=1, end_line=2, claim="main"
            )
            result = EvidenceValidator(root).validate(evidence)
            self.assertTrue(result.valid)

    def test_report_evidence_distinguishes_source_from_claim(self):
        source = b"// demo\nint main() { return 0; }\n"
        commit = "1" * 40
        path = "kernel.c"
        bundle = ProjectBundle(
            project=ProjectInfo(project_id="demo", project_name="Demo", commit_sha=commit),
            functions=[FunctionInfo(
                project_id="demo", commit_sha=commit, function_id="f", function_name="main", file_path=path,
                start_line=2, end_line=2, start_byte=8, end_byte=len(source) - 1,
                code_hash=sha256(source[8:-1]).hexdigest(), parse_status="ok",
            )],
            call_edges=[], structs=[], commits=[],
        )
        ref = EvidenceRef(project_id="demo", file_path=path, start_line=2, end_line=2, symbol="main",
                          claim="The source index records main at this location.")
        self.assertEqual(ReportEvidenceValidator(bundle).check(ref).source_status, "unavailable")
        with tempfile.TemporaryDirectory() as directory, patch("osinsight.verification.report_evidence.subprocess.run") as git:
            root = Path(directory)
            other_repo = root / "other.git"
            (other_repo / "objects").mkdir(parents=True)
            (other_repo / "HEAD").touch()
            self.assertEqual(ReportEvidenceValidator(bundle, source_root=root).check(ref).source_status, "unavailable")
            git.assert_not_called()
            repo = root / "demo.git"
            (repo / "objects").mkdir(parents=True)
            (repo / "HEAD").touch()
            validator = ReportEvidenceValidator(bundle, source_root=root)
            git.return_value.returncode = 0
            git.return_value.stdout = source
            self.assertEqual(validator.check(ref).claim_status, "verified")
            self.assertEqual(git.call_args.args[0][2], str(repo.resolve()))
            self.assertEqual(git.call_args.args[0][-1], f"{commit}:{path}")
            arbitrary = ref.model_copy(update={"claim": "The kernel uses a memory allocator."})
            check = validator.check(arbitrary)
            self.assertEqual((check.source_status, check.claim_status), ("verified", "needs_review"))
            self.assertEqual(validator.check(ref.model_copy(update={"file_path": "../kernel.c"})).claim_status,
                             "unsupported")
            git.return_value.stdout = source.replace(b"0", b"1")
            altered = ReportEvidenceValidator(bundle, Path.cwd()).check(ref)
            self.assertEqual((altered.source_status, altered.claim_status), ("mismatch", "unsupported"))


if __name__ == "__main__":
    unittest.main()

