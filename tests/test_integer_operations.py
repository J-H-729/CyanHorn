from types import SimpleNamespace
import unittest

from osinsight.analysis.function_context import definition
from osinsight.analysis.integer_operations import integer_evidence, integer_operation, integer_pairs


def c(body, typ="unsigned"):
    return definition(f"{typ} compact({typ} x) {{ {body} }}".encode(), "compact", ".c")


def rust(body, typ="u32"):
    return definition(f"fn scale(x: {typ}) -> {typ} {{ {body} }}".encode(), "scale", ".rs")


class IntegerOperationTests(unittest.TestCase):
    def test_bit_count_must_account_for_each_set_bit_and_return_the_accumulator(self):
        body = "unsigned n = 0; while (x) { n++; x &= x - 1; } return n;"
        self.assertEqual(integer_operation(c(body)).kind, "popcount")
        for altered in (body.replace("= 0;", "= 1;"), body.replace("n++", "n += 2"),
                        body.replace("x - 1", "x - 2"), body.replace("return n", "return x"),
                        body.replace("n++;", "log(x); n++;"), body.replace("&= x - 1", ">>= 1")):
            with self.subTest(body=altered):
                self.assertIsNone(integer_operation(c(altered)))
        self.assertIsNone(integer_operation(c(body, "int")))
        self.assertIsNone(integer_evidence(c(body, "uint64_t"), rust("x.count_ones()")))

    def test_bound_requires_agreement_on_direction_literal_and_unsigned_domain(self):
        high = c("return x > 255u ? 255u : x;")
        self.assertIn("均可表示", integer_evidence(rust("x.min(255)"), high))
        self.assertIn("上限", integer_evidence(high, rust("return x.min(255u32);")))
        for other in (rust("x.min(254)"), rust("x.max(255)"), rust("x.min(255)", "i32"),
                      rust("x.min(255); x"), rust("observe(x); x.min(255)"), rust("x.min(256)", "u8")):
            with self.subTest(other=other):
                self.assertIsNone(integer_evidence(high, other))
        self.assertIsNone(integer_operation(c("return x > 255u ? 254u : x;")))
        self.assertIsNone(integer_operation(c("return x > 99999999999999999999999u ? 99999999999999999999999u : x;")))
        self.assertIsNone(integer_evidence(c("return x > 255u ? 255u : x;", "uint64_t"), rust("x.min(255)")))

    def test_unreadable_or_occupied_alternative_cannot_establish_unique_pair(self):
        def item(name):
            return SimpleNamespace(function_id=name, function_name=name, file_path="src/scale.c", parse_status="ok")

        def read(fn):
            return f"unsigned {fn.function_name}(unsigned x) {{ return x > 31u ? 31u : x; }}".encode()

        left, right, alternative = (item(s) for s in ("bound", "quota", "shade"))
        def pairs(historical, reader):
            return list(integer_pairs([left], historical, {"bound"}, {"quota"}, read, reader, 1))
        self.assertEqual(pairs([right], read), [(left, right)])
        self.assertFalse(pairs([right, alternative], read))
        self.assertFalse(pairs([right, alternative], lambda fn: None if fn is alternative else read(fn)))

