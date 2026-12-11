"""Source-only candidates for small functions that count set bits or bound an integer."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
import re

from .function_context import definition
from .function_parts import integer_signature, returned_expression
from .project_analysis import auxiliary_source


@dataclass(frozen=True)
class Operation:
    kind: str
    width: int | None  # C unsigned int has no fixed width in the source.
    bound: int | None
    detail: str


def _unsigned_width(type_name, language):
    if language == ".c" and type_name in {"unsigned", "unsigned int"}:
        return None
    pattern = r"uint(8|16|32|64)_t" if language == ".c" else r"u(8|16|32|64)"
    found = re.fullmatch(pattern, type_name)
    return int(found[1]) if found else 0


def _popcount_loop(body, arg):
    # Require the complete initialization, loop, induction step and return. Bit length,
    # parity and loops with side effects can contain either of these bit tricks as well.
    match = re.fullmatch(r"\s*(?:unsigned(?:\s+int)?|uint(?:8|16|32|64)_t)\s+([A-Za-z_]\w*)"
                         r"\s*=\s*0[uU]?\s*;\s*(.*?)\s*return\s+\1\s*;\s*}\s*", body, re.S)
    if not match or match[1] == arg:
        return None
    count, loop = re.escape(match[1]), match[2]
    cond = arg + r"(?:\s*!=\s*0[uU]?)?"
    shift = arg + r"\s*>>=\s*1[uU]?"
    add_bit = count + r"\s*\+=\s*" + arg + r"\s*&\s*1[uU]?\s*;"
    scan = "每轮累加最低位的值并右移一位，输入变为零时返回计数"
    if re.fullmatch(r"for\s*\(\s*;\s*" + cond + r"\s*;\s*" + shift +
                    r"\s*\)\s*(?:" + add_bit + r"|\{\s*" + add_bit + r"\s*})", loop):
        return scan
    block = re.fullmatch(r"while\s*\(\s*" + cond + r"\s*\)\s*\{(.*)}", loop, re.S)
    if not block:
        return None
    statements = [stmt.strip() for stmt in block[1].split(";")]
    if len(statements) != 3 or statements[-1]:
        return None
    first, second, _ = statements
    if re.fullmatch(add_bit, first + ";") and re.fullmatch(shift, second):
        return scan
    increment = r"(?:\+\+\s*" + count + "|" + count + r"\s*(?:\+\+|\+=\s*1[uU]?))"
    decrement = arg + r"\s*-\s*1[uU]?"
    clear = arg + r"\s*(?:&=|=\s*" + arg + r"\s*&)\s*(?:\(\s*" + decrement + r"\s*\)|" + decrement + ")"
    if any(re.fullmatch(increment, inc) and re.fullmatch(clear, step)
           for inc, step in ((first, second), (second, first))):
        return "每轮清除最低置位并将计数加一，输入变为零时返回计数"
    return None


def integer_operation(fn):
    if not fn or len(fn.parameters) != 1 or len(fn.body) > 2048:
        return None
    signature = integer_signature(fn)
    if not signature:
        return None
    (typ,), result = signature
    width = _unsigned_width(typ, fn.language)
    if width == 0 or _unsigned_width(result, fn.language) == 0:
        return None
    arg = re.escape(fn.parameters[0][0])
    if fn.language == ".rs":
        expr = fn.body.strip().removesuffix("}").strip()
        if direct := re.fullmatch(r"return\s+([^;{}]+);", expr):
            expr = direct[1].strip()
        if re.fullmatch(arg + r"\s*\.\s*count_ones\s*\(\s*\)", expr) and result == "u32":
            return Operation("popcount", width, None, "直接返回无符号整数的 count_ones() 调用结果")
        clamp = re.fullmatch(arg + r"\s*\.\s*(min|max)\s*\(\s*(0|[1-9]\d{0,19})(?:" + typ + r")?\s*\)", expr)
        if not clamp:
            return None
        kind, literal = clamp.groups()
        detail = f"调用 {kind}，取输入与 {literal} 的{'较小' if kind == 'min' else '较大'}值"
    else:
        if detail := _popcount_loop(fn.body, arg):
            return Operation("popcount", width, None, detail)
        expr = returned_expression(fn)
        if not isinstance(expr, tuple) or len(expr) != 3 or expr[:2] not in {("min", "$0"), ("max", "$0")}:
            return None
        digits = re.fullmatch(r"(0|[1-9]\d{0,19})[uU]?", expr[2])
        if not digits:
            return None
        kind, literal = expr[0], digits[1]
        direction = "超过" if kind == "min" else "低于"
        detail = f"用条件判断在输入{direction} {literal} 时取 {literal}，其余取输入值"
    bound = int(literal)
    # The C standard guarantees at least 16 value bits for unsigned int.
    if typ == result and bound < 1 << (width or 16):
        return Operation(kind, width, bound, detail)
    return None


def _comparable(left, right):
    return (left.kind == right.kind and left.bound == right.bound and
            (left.width == right.width or (None in (left.width, right.width) and left.kind != "popcount")))


def integer_evidence(left, right):
    first, second = integer_operation(left), integer_operation(right)
    if not first or not second or not _comparable(first, second):
        return None
    label = "统计无符号输入中的置位数" if first.kind == "popcount" else (
        f"将无符号输入的{'上限' if first.kind == 'min' else '下限'}设为 {first.bound}")
    note = "比较范围为两种无符号类型均可表示的输入。" if first.width != second.width else ""
    return f"两侧均{label}。待比作品{first.detail}。历史作品{second.detail}。{note}"


def _files(functions):
    grouped = defaultdict(lambda: defaultdict(list))
    for fn in functions:
        path = PurePosixPath(fn.file_path)
        if path.suffix in {".c", ".rs"} and not auxiliary_source(fn.file_path):
            grouped[path.with_suffix("")][path.suffix].append(fn)
    return grouped


def _operations_in_file(functions, read):
    operations = defaultdict(list)
    for fn in functions:
        if fn.parse_status not in {None, "ok"}:
            continue
        fragment = read(fn)
        if fragment is None:
            return {}  # A missing definition might be a second implementation of the same operation.
        source = definition(fragment, fn.function_name, PurePosixPath(fn.file_path).suffix)
        if op := integer_operation(source):
            operations[op.kind, op.bound].append((fn, op))
    return operations


def integer_pairs(left, right, available_left, available_right, read_left, read_right, limit):
    """Keep an unambiguous rewrite within corresponding files. Scan complete files or skip them."""
    if limit <= 0 or not available_left or not available_right:
        return
    a, b = _files(left), _files(right)
    budget = 128
    for path in sorted(a.keys() & b.keys()):
        if len(a[path]) != 1 or len(b[path]) != 1:
            continue
        first, = a[path].values()
        second, = b[path].values()
        size = len(first) + len(second)
        if (size > budget or not any(fn.function_id in available_left for fn in first)
                or not any(fn.function_id in available_right for fn in second)):
            continue
        budget -= size
        x, y = _operations_in_file(first, read_left), _operations_in_file(second, read_right)
        for key in sorted(x.keys() & y.keys()):
            # Include occupied functions when testing uniqueness to avoid arbitrary matches.
            if len(x[key]) != 1 or len(y[key]) != 1:
                continue
            new, op = x[key][0]
            old, other = y[key][0]
            if new.function_id in available_left and old.function_id in available_right and _comparable(op, other):
                yield new, old
                limit -= 1
                if limit == 0:
                    return
