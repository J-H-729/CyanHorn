import unittest
from types import SimpleNamespace

from osinsight.analysis.function_context import definition
from osinsight.analysis.rounding import rounding_evidence, rounding_operation


def rust(expr, name="align_ceil", typ="u64"):
    return definition(f"pub(crate) const fn {name}(x: {typ}, y: {typ}) -> {typ} {{ {expr} }}".encode(), name, ".rs")


class RoundingTests(unittest.TestCase):
    def test_delegation_requires_the_actual_arguments_and_the_complete_helper(self):
        caller = rust("mask_low(x + y - 1, y)")
        peer = rust("(x + y - 1) & !(y - 1)", "align_up")
        guarded = ('if y.is_power_of_two() { x & !(y - 1) } else if y == 0 { x } '
                   'else { panic!("invalid"); }')
        helper = rust(guarded, "mask_low")
        clue = rounding_evidence(caller, peer, [helper, None])
        self.assertIn("粒度为零时返回传入的中间值", clue)
        self.assertIn("没有粒度检查", clue)
        reversed_clue = rounding_evidence(peer, caller, [None, helper])
        self.assertIn("mask_low", reversed_clue.split("历史作品")[1])
        self.assertIsNone(rounding_evidence(caller, peer))
        for body in (guarded.replace("== 0", "!= 0"), guarded.replace("{ x }", "{ y }"),
                     guarded.replace("x &", "x |"), guarded.replace('panic!("invalid");', '0')):
            self.assertIsNone(rounding_evidence(caller, peer, [rust(body, "mask_low"), None]))
        mask = "x & !(y - 1)"
        for wrong in (rust(mask, "another"), rust(mask, "mask_low", "u32")):
            self.assertIsNone(rounding_evidence(caller, peer, [wrong, None]))
        for call in ("mask_low(y + x - 1, x)", "mask_low(x + y, y)", "mask_low(x + y - 1, x)",
                     "mask_low(x + y - 1, y) + 1", "log(); mask_low(x + y - 1, y)"):
            self.assertIsNone(rounding_evidence(rust(call), peer, [helper, None]))
        self.assertIn("先将粒度减一", rounding_evidence(rust("mask_low(x + (y - 1), y)"), peer,
                                                  [rust(mask, "mask_low"), None]))

    def test_ambiguity_note_requires_distinct_verified_definitions_on_both_sides(self):
        from osinsight.verification.report_evidence import _verify_rounding_note

        refs = [SimpleNamespace(project_id=project, file_path="math.rs", symbol=name, start_line=i, end_line=i)
                for i, (project, name) in enumerate([("a", "floor"), ("a", "ceil_div"), ("b", "div_ceil")], 1)]
        def validator(project):
            return SimpleNamespace(project=SimpleNamespace(project_id=project),
                                   parsed_definition=lambda ref: rust("(x + y - 1) / y", ref.symbol))
        def check(indices, verified):
            return _verify_rounding_note({"dimension": "rounding_ambiguity", "evidence_indices": indices},
                                         refs, verified, validator("a"), validator("b"))
        self.assertIn("无法确定唯一", check([0, 1, 2], {0, 1, 2}))
        self.assertIsNone(check([0, 0, 2], {0, 1, 2}))
        self.assertIsNone(check([0, 1, 2], {0, 2}))
        self.assertIsNone(check([0, 1], {0, 1, 2}))

    def test_roles_and_unsigned_intermediates(self):
        mask, alternate = rust("(x + y - 1) & !(y - 1)"), rust("((x - 1) | (y - 1)) + 1", "align_up")
        self.assertIn("中间运算可表示", rounding_evidence(mask, alternate))
        for other in (rust("(x + y - 1) / y", "div_ceil"), rust("(y + x - 1) & !(x - 1)"),
                      rust("(x + y) & !(y - 1)"), rust("(x + y - 1) & !(y - 1)", typ="i64"),
                      rust("sample(); (x + y - 1) & !(y - 1)")):
            self.assertIsNone(rounding_evidence(mask, other))
        self.assertIsNone(rounding_operation(definition(
            b"unsigned align_up(unsigned v) { return (v + PAGE_SIZE) & !(PAGE_SIZE - 1); }", "align_up", ".c")))

    def test_checked_add_requires_matching_result_and_failure_paths(self):
        body = ('assert!(y.is_power_of_two()); let m = y - 1; if x & m == 0 { x } else { '
                'if let Some(v) = (x | m).checked_add(1) { v } else { panic!("overflow") } }')
        fn = rust(body)
        self.assertIn("溢出", rounding_operation(fn)[1])
        for modified in (body.replace("==", "!="), body.replace("{ v }", "{ x }"),
                         body.replace('panic!("overflow")', '0'), body.replace("checked_add(1)", "checked_add(2)")):
            self.assertIsNone(rounding_operation(rust(modified)))

    def test_quotient_correction_cannot_narrow_or_increment_the_wrong_value(self):
        source = ("uint32_t div_ceil(uint32_t size, uint32_t n) { uint32_t q = size / n; "
                  "if (q * n != size) q++; return q; }")
        def operation(s):
            return rounding_operation(definition(s.encode(), "div_ceil", ".c"))
        self.assertEqual(operation(source)[0], "ceil_div")
        for altered in (source.replace("uint32_t q", "uint8_t q"), source.replace("q++", "n++"),
                        source.replace("!= size", "== size"), source.replace("return q", "return n")):
            self.assertIsNone(operation(altered))
