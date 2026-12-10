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
