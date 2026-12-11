from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from zip_project import UploadError, prepare_uploaded_project
from index_c_project import IndexerUnavailable, rust_definitions
from flask import template_rendered
from run_app import create_app


def upload(files):
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    payload.seek(0)
    return SimpleNamespace(filename="kernel.zip", stream=payload)


class SourceZipTests(unittest.TestCase):
    def test_delegated_rounding_checks_each_helper_against_its_call_and_snapshot(self):
        from osinsight.analysis import build_comparison_report
        from osinsight.verification import ReportEvidenceValidator, verify_comparison

        try:
            rust_definitions({"probe.rs": b"fn probe() {}"})
        except IndexerUnavailable as error:
            self.skipTest(str(error))
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            bundles, validators = [], []
            for side, helper in (("allocator", "mask_low"), ("library", "clear_low")):
                work = Path(directory) / side
                work.mkdir()
                source = (f"fn {helper}(x: u32, a: u32) -> u32 {{ x & !(a - 1) }}\n"
                          f"fn align_up(x: u32, a: u32) -> u32 {{ {helper}(x + a - 1, a) }}")
                loader, repo = prepare_uploaded_project(upload({side + "/math.rs": source.encode()}), work)
                entry, = loader.catalog()
                bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
                bundles.append(bundle)
                validators.append(ReportEvidenceValidator(bundle, repo))
            raw = build_comparison_report(*bundles, read_new_definition=validators[0].verified_fragment,
                                          read_historical_definition=validators[1].verified_fragment)
            report, checks = verify_comparison(raw, *validators)
            pair, = [row for row in report.function_comparison if row["match"] == "rounding_operation"]
            self.assertTrue(all(c.claim_status == "verified" for c in checks))
            a, b = pair["rounding_helper_indices"]
            self.assertEqual(len(set(pair["evidence_indices"] + [a, b])), 4)
            self.assertEqual([report.evidence[i].symbol for i in (a, b)], ["mask_low", "clear_low"])
            self.assertIn("clear_low", pair["source_clue"])
            for indices in ([None, b], [b, a], [True, b], [999, b], [a], pair["evidence_indices"]):
                invalid = raw.model_copy(update={"function_comparison": [dict(pair, rounding_helper_indices=indices)]})
                result, _ = verify_comparison(invalid, *validators)
                self.assertEqual(result.function_comparison[0]["verification_status"], "unsupported")
                self.assertNotIn("source_clue", result.function_comparison[0])
            bundles[0].call_edges.clear()
            validators[0] = ReportEvidenceValidator(bundles[0], validators[0].source_repos[0])
            result, _ = verify_comparison(raw.model_copy(update={"function_comparison": [pair]}), *validators)
            self.assertNotIn("source_clue", result.function_comparison[0])

    def test_partial_pair_needs_verified_caller_and_a_local_call_edge(self):
        from osinsight.analysis import build_comparison_report
        from osinsight.verification import ReportEvidenceValidator, verify_comparison

        inline = b"unsigned page_id(unsigned x) { return (x >> 12) + 1; }"
        factored = (b"unsigned frame(unsigned x) { return x >> 12; }\n"
                    b"unsigned page_id(unsigned x) { return frame(x) + 1; }")
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            validators, bundles = [], []
            for folder, source in (("new", factored), ("old", inline)):
                work = Path(directory) / folder
                work.mkdir()
                loader, repo = prepare_uploaded_project(upload({"kernel/page.c": source}), work)
                entry, = loader.catalog()
                bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
                bundles.append(bundle)
                validators.append(ReportEvidenceValidator(bundle, repo))
            def compare(limit):
                return build_comparison_report(*bundles, pair_limit=limit,
                                               read_new_definition=validators[0].verified_fragment,
                                               read_historical_definition=validators[1].verified_fragment)

            self.assertEqual(len(compare(1).function_comparison), 1)
            report, checks = verify_comparison(compare(2), *validators)
            anchor, part = report.function_comparison
            self.assertEqual(part["match"], "extracted_helper")
            self.assertEqual(part["caller_evidence_index"], anchor["evidence_indices"][0])
            self.assertTrue(all(check.source_status == "verified" for check in checks))
            self.assertIn("x >> 12", part["source_clue"])
            for bad_index in (anchor["evidence_indices"][1], 99, True):
                bad = report.model_copy(update={"function_comparison": [dict(part, caller_evidence_index=bad_index)]})
                checked, _ = verify_comparison(bad, *validators)
                row, = checked.function_comparison
                self.assertNotIn("source_clue", row)
                self.assertEqual(row["verification_status"], "unsupported")
            bundles[0].call_edges.clear()
            checked, _ = verify_comparison(report, ReportEvidenceValidator(bundles[0], validators[0].source_repos[0]),
                                           validators[1])
            self.assertNotIn("source_clue", checked.function_comparison[1])

    def test_rust_helper_lookup_respects_free_function_scope(self):
        try:
            rust_definitions({"probe.rs": b"fn probe() {}"})
        except IndexerUnavailable as error:
            self.skipTest(str(error))
        source = (b"mod other { pub fn page(x: u32) -> u32 { x >> 12 } }\n"
                  b"use other::page;\n"
                  b"fn local(x: u32) -> u32 { x + 1 }\n"
                  b"fn encode(x: u32) -> u32 { page(x) | local(x) }")
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            loader, _ = prepare_uploaded_project(upload({"kernel.rs": source}), Path(directory))
            entry, = loader.catalog()
            bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
            calls = {edge.callee: edge for edge in bundle.call_edges}
            self.assertFalse(calls["page"].candidate_ids)
            self.assertEqual(calls["local"].candidate_ids, [next(fn.function_id for fn in bundle.functions
                                                                if fn.function_name == "local")])
            self.assertEqual(calls["local"].resolution, "unresolved")

    def test_web_report_explains_renames_and_opposite_returns(self):
        old = {"kernel/unit.c": b"int previous(int x) { return x * 23 + 4; }\n"
                                b"int gate(void) { return 0; }\n"
                                b"int prepare_cache(void) { map_frames(); flush_page_table(); return 1; }\n"}
        new = {"kernel/unit.c": b"int updated(int x) { return x * 23 + 4; }\n"
                                b"int gate(void) { return 1; }\n"
                                b"int prepare_memory(void) { flush_page_table(); map_frames(); return 0; }\n"}
        with TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            root.joinpath("old").mkdir()
            history, repo = prepare_uploaded_project(upload(old), root / "old")
            app = create_app(history, history, historical_source_repo=repo)
            contexts = []
            def capture(sender, template, context, **extra):
                if template.name == "home.html":
                    contexts.append(context)
            with app.test_client() as client, template_rendered.connected_to(capture, app), patch(
                "osinsight.comparison_workflow.LLMConfig.from_env", side_effect=ValueError("offline")
            ):
                source = upload(new)
                response = client.post("/?view=comparison", data={
                    "source_zip": (source.stream, "new.zip"), "query": "C", "with_llm": "1"})
            self.assertEqual(response.status_code, 200)
            ctx, = contexts
            report = ctx["report"]
            self.assertEqual(report["llm_summary"]["status"], "unavailable")
            pairs = {row["new_symbol"]: row for row in report["comparison"]["function_comparison"]}
            self.assertEqual(pairs["updated"]["match"], "renamed_definition")
            self.assertEqual(pairs["prepare_memory"]["shared_call_spellings"], ["flush_page_table", "map_frames"])
            self.assertEqual(pairs["gate"]["observed_difference"], "返回语句的字面量不同。待比作品为 1，历史作品为 0。")
            self.assertTrue(all(row["source_status"] == "verified" for row in report["evidence_checks"]))
            self.assertNotIn("observed_difference", pairs["prepare_memory"])
            for exported in ctx["exports"].values():
                self.assertIn("返回语句的字面量不同", exported)
                self.assertIn("没有可用的 Git 提交历史", exported)
                self.assertIn("替换声明名", exported)
                self.assertIn("模型导读暂不可用", exported)

    def test_rust_and_mixed_upload(self):
        try:
            rust_definitions({"probe.rs": b"fn probe() {}"})
        except IndexerUnavailable as error:
            self.skipTest(str(error))
        rust = ("// 内核🙂\r\nstruct Fs;\r\nimpl Fs {\r\n"
                "    async fn open(&self) {\r\n        self.read().await;\r\n    }\r\n"
                "    async fn read(&self) {}\r\n}\r\n"
                "trait Api { fn declared_only(); }\r\n"
                "fn outer() { fn inner() { tick(); } inner(); }\r\n").encode()
        for mixed in (False, True):
            files = {"kernel/src/fs.rs": rust, "Cargo.toml": b'[package]\nname = "demo"'}
            if mixed:
                files["kernel/port.c"] = b"int port(void) { return 1; }\n"
            with self.subTest(mixed=mixed), TemporaryDirectory(dir=Path.cwd()) as directory:
                loader, _ = prepare_uploaded_project(upload(files), Path(directory))
                row, = loader.catalog()
                bundle = loader.load_bundle(row["project_id"], row["commit_sha"])
                self.assertEqual(bundle.project.language, ["C", "Rust"] if mixed else ["Rust"])
                functions = {item.function_name: item for item in bundle.functions}
                self.assertEqual(set(functions), {"open", "read", "inner", "outer"} | ({"port"} if mixed else set()))
                method = functions["open"]
                self.assertEqual((method.start_line, method.end_line), (4, 6))
                snippet = rust[method.start_byte:method.end_byte]
                self.assertTrue(snippet.startswith(b"async fn open"))
                self.assertEqual(sha256(snippet).hexdigest(), method.code_hash)
                self.assertEqual([(edge.callee, edge.start_line) for edge in bundle.call_edges
                                  if edge.caller_id == method.function_id], [("self.read", 5)])
                self.assertEqual([edge.callee for edge in bundle.call_edges
                                  if edge.caller_id == functions["outer"].function_id], ["inner"])
                self.assertEqual(bundle.commits, [])

    def test_archive_with_no_supported_source(self):
        with TemporaryDirectory(dir=Path.cwd()) as directory, self.assertRaisesRegex(UploadError, r"\.c 或 \.rs"):
            prepare_uploaded_project(upload({"Cargo.toml": b"[package]"}), Path(directory))
