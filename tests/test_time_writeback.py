import unittest

from osinsight.analysis.function_context import context_evidence, definition
from osinsight.analysis.time_writeback import time_writeback


WRITER = """pub fn sys_gettimeofday(buf: *mut TimeVal) -> Result {
    let sample = get_timeval();
    let mut out = UserBufferWriter::new(buf, core::mem::size_of::<TimeVal>())?;
    out.copy_one_to_user(&sample, 0);
    Ok(0)
}"""
COPY = """pub fn sys_gettimeofday(tv: *mut TimeVal, tz: *mut TimeZone) -> isize {
    if !tv.is_null() {
        let asid = current_user_token();
        let sample = &TimeVal::now();
        copy_to_user(asid, sample, tv);
    }
    SUCCESS
}"""


def parse(text):
    return definition(text.encode(), "sys_gettimeofday", ".rs")


class TimeWritebackTests(unittest.TestCase):
    def test_two_routes_retain_operands_and_boundary(self):
        writer, copy = parse(WRITER), parse(COPY)
        for first, second in [(writer, copy), (copy, writer)]:
            evidence = context_evidence(first, second)
            for term in ("get_timeval()", "TimeVal::now()", "out.copy_one_to_user", "copy_to_user"):
                self.assertIn(term, evidence)
        self.assertIn("偏移 0", time_writeback(writer).operation)
        self.assertIn("仅在 tv 非空时", time_writeback(copy).boundary)
        self.assertIn("时区参数 tz", time_writeback(copy).boundary)

    def test_distinguish_other_operands_and_control_flow(self):
        variants = (
            WRITER.replace("&sample", "&other"), WRITER.replace("out.copy", "other.copy"),
            WRITER.replace("new(buf", "new(other"), WRITER.replace(", 0);", ", 1);"),
            WRITER.replace("let sample", "return Ok(0); let sample"),
            WRITER.replace("get_timeval()", "cached_timeval()"),
            WRITER.replace("out.copy_one_to_user(&sample, 0);", "// out.copy_one_to_user(&sample, 0);"),
            COPY.replace("!tv.is_null()", "!tz.is_null()"), COPY.replace("sample, tv", "tv, sample"),
            COPY.replace("sample, tv", "sample, tz"), COPY.replace("if !tv", "if tv"),
            COPY.replace("let sample", "let tv").replace("asid, sample", "asid, tv"),
            COPY.replace(": *mut TimeVal", ": *mut Other"),
        )
        for source in variants:
            with self.subTest(source=source):
                self.assertIsNone(time_writeback(parse(source)))
