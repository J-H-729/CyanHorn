"""Recognize address rounding and ceiling division in complete unsigned integer helpers."""

from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
import re
from typing import Generic, TypeVar

from ..schemas import FunctionInfo
from .function_context import definition
from .function_parts import integer_signature, local_helper_calls, returned_expression


_ROUND_NAME = re.compile(r"(?:align_(?:up|ceil)|round_?up(?:_to)?|ceil_div|div_(?:ceil|round_?up))")
_UNSIGNED = {".rs": re.compile(r"u(?:8|16|32|64|128|size)"),
             ".c": re.compile(r"unsigned(?: (?:char|short|int|long))?|uint(?:8|16|32|64)_t|size_t")}

# Keys represent the parsed return expression; leaves denote parameter positions.
_VALUE, _STEP = "$0", "$1"
_MASK = ("-", _STEP, "1")
_BIASED = ("-", ("+", _VALUE, _STEP), "1")
_FORMULAS = {
    ("/", _BIASED, _STEP): ("ceil_div", "将输入与除数相加、减一，再除以除数"),
    ("/", ("+", _VALUE, _MASK), _STEP): ("ceil_div", "将除数减一后加到输入，再除以除数"),
    ("&", _BIASED, ("~", _MASK)): ("align_up", "直接加上对齐粒度、减一，再用掩码清除低位，函数体内没有粒度检查"),
    ("&", ("+", _VALUE, _MASK), ("~", _MASK)): ("align_up", "直接加上对齐掩码，再清除对应低位，函数体内没有粒度检查"),
    ("+", ("|", ("-", _VALUE, "1"), _MASK), "1"): ("align_up", "先将输入减一，与对齐掩码按位或后加一"),
}


def _checked_address(body):
    # An already-aligned input bypasses the addition. On the other path the success
    # arm must return the actual checked sum, and overflow must not produce an address.
    match = re.fullmatch(
        r"assert ! \( @1 \. is_power_of_two \( \)(?: , @)? \) ; "
        r"let (?P<mask>[A-Za-z_]\w*) = @1 - 1 ; "
        r"if @0 & (?P=mask) == 0 \{ @0 } else \{ "
        r"if let Some \( (?P<sum>[A-Za-z_]\w*) \) = \( @0 \| (?P=mask) \) \. checked_add \( 1 \) "
        r"\{ (?P=sum) } else \{ panic ! \( @ \)(?: ;)? } } }", body)
    return bool(match)


def _unsigned_signature(fn):
    if not fn or len(fn.body) > 2048 or len(fn.parameters) not in (1, 2):
        return None
    signature = integer_signature(fn)
    if signature is None:
        return None
    types, result = signature
    if not _UNSIGNED[fn.language].fullmatch(result) or any(t != result for t in types):
        return None
    return signature


def _parameter_body(fn):
    names = {p[0]: f"@{i}" for i, p in enumerate(fn.parameters)}
    return " ".join(names.get(t, t) for t in re.findall(r"\w+|!=|==|\+\+|\S", fn.body))


def _biased_call(fn):
    if not fn or fn.language != ".rs" or len(fn.parameters) != 2 or not _unsigned_signature(fn):
        return None
    qualified = re.match(r"\s*(?:return\s+)?(?P<path>(?:[A-Za-z_]\w*\s*::\s*)+(?P<leaf>[A-Za-z_]\w*))\s*(?=\()", fn.body)
    if qualified:
        start, end = qualified.span("path")
        fn = replace(fn, body=fn.body[:start] + qualified["leaf"] + fn.body[end:])
    expr = returned_expression(fn)
    if (isinstance(expr, tuple) and len(expr) == 3 and expr[0].startswith("call ")
            and expr[1] in (_BIASED, ("+", _VALUE, _MASK)) and expr[2] == _STEP):
        if qualified:
            return ("call " + re.sub(r"\s+", "", qualified["path"]), *expr[1:])
        return expr
    return None


def rounding_callee(fn):
    call = _biased_call(fn)
    return call[0][5:] if call else None


_Target = TypeVar("_Target")


@dataclass(frozen=True)
class RustHelperCall(Generic[_Target]):
    target: _Target
    spelling: str
    path: str
    caller_file: str
    import_line: int | None


def _delegated_operation(fn, helper):
    call = _biased_call(fn)
    if not call or not helper:
        return None
    spelling = call[0][5:]
    name = spelling.split("::")[-1]
    target_description = spelling
    if isinstance(helper, RustHelperCall):
        if helper.spelling != spelling:
            return None
        name = helper.path.split("::")[-1]
        if helper.import_line is not None:
            target_description = f"{spelling}（由 {helper.caller_file}:{helper.import_line} 导入，对应 {helper.path}）"
        helper = helper.target
    if (not helper or name != helper.name or helper.language != fn.language
            or _unsigned_signature(fn) != _unsigned_signature(helper)):
        return None
    body = _parameter_body(helper)
    if returned_expression(helper) == ("&", _VALUE, ("~", _MASK)):
        detail = "直接用掩码清除低位"
    elif re.fullmatch(
        r"if @1 \. is_power_of_two \( \) \{ @0 & ! \( @1 - 1 \) } "
        r"else if @1 == 0 \{ @0 } else \{ panic ! \( @ \)(?: ;)? } }", body
    ):
        detail = "在粒度为二次幂时用掩码清除低位，粒度为零时返回传入的中间值，其他粒度触发 panic"
    else:
        return None
    bias = "先将地址与粒度相加，再减一" if call[1] == _BIASED else "先将粒度减一，再与地址相加"
    return "align_up", f"{bias}，把结果和原粒度传给 {target_description}。该辅助函数{detail}"


def rounding_operation(fn, helper=None):
    if helper is not None:
        return _delegated_operation(fn, helper)
    signature = _unsigned_signature(fn)
    if not signature:
        return None
    types, result = signature
    body = _parameter_body(fn)
    if len(types) == 1:
        direct = re.fullmatch(r"return (.+) ; }", body) or (
            fn.language == ".rs" and re.fullmatch(r"(.+) }", body))
        invert = "!" if fn.language == ".rs" else "~"
        if direct and re.fullmatch(r"\( @0 \+ ([A-Z][A-Z_0-9]*) \) & " + invert + r" \( \1 - 1 \)", direct[1]):
            return "next_boundary", "加上完整的固定步长，再用掩码清除低位"
        return None
    if op := _FORMULAS.get(returned_expression(fn)):
        return op
    if fn.language == ".c":
        # Quotient and product use the declared input width, avoiding a narrowing temporary.
        match = re.fullmatch(re.escape(result) + r" ([A-Za-z_]\w*) = @0 / @1 ; "
                             r"if \( \1 \* @1 != @0 \) (?:\1 \+\+ ;|\{ \1 \+\+ ; }) return \1 ; }", body)
        if match:
            return "ceil_div", "先取整数商，商与除数的乘积不等于原输入时将商加一"
    if fn.language == ".rs":
        if _checked_address(body):
            return "align_up", "先检查粒度为二次幂，已对齐时直接返回输入，否则检查加一是否溢出，溢出时触发 panic"
        if body == "if @0 % @1 == 0 { @0 / @1 } else { ( @0 / @1 ) + 1 } }":
            return "ceil_div", "先检查余数，能整除时返回整数商，否则将商加一"
        if body in {"@0 . div_ceil ( @1 ) }", "return @0 . div_ceil ( @1 ) ; }"}:
            return "ceil_div", "直接返回无符号整数的 div_ceil 调用结果"
    return None


def rounding_evidence(first, second, helpers=(None, None)):
    if not first or not second or not all(_ROUND_NAME.fullmatch(fn.name) for fn in (first, second)):
        return None
    left, right = (rounding_operation(fn, helper) for fn, helper in zip((first, second), helpers, strict=True))
    if not left or not right or left[0] != right[0]:
        return None
    if left[0] == "ceil_div":
        scope = "除数非零且中间运算可表示时，两侧都返回向上取整的商。"
    elif left[0] == "align_up":
        scope = "输入为正、对齐粒度为二次幂且中间运算可表示时，两侧都返回向上对齐的地址。"
    else:
        return None
    return f"{scope}待比作品{left[1]}。历史作品{right[1]}。"


def rounding_difference(first, second, helpers=(None, None)):
    if not first or not second or first.name != second.name:
        return None
    left, right = (rounding_operation(fn, helper) for fn, helper in zip((first, second), helpers, strict=True))
    if not left or not right or left[0] == right[0]:
        return None
    behavior = {"next_boundary": "前进一个固定步长", "align_up": "保留传入的地址",
                "ceil_div": "返回输入除以步长所得的商"}
    return ("对已经按相同二次幂粒度对齐的正输入，在中间运算可表示时，"
            f"待比作品{behavior[left[0]]}，历史作品{behavior[right[0]]}。")


def rounding_files(functions):
    return {fn.file_path for fn in functions if _ROUND_NAME.fullmatch(fn.function_name)
            and PurePosixPath(fn.file_path).suffix in {".c", ".rs"}}


@dataclass(frozen=True)
class IndexedRounding:
    function: FunctionInfo
    kind: str
    helper: FunctionInfo | None = None


def rounding_index(functions, files, read, edges=(), module_helper=None):
    """Examine all short definitions in the nominated files, including differently named duplicates."""
    candidates = [fn for fn in functions if fn.file_path in files and fn.end_line - fn.start_line <= 32]
    if len(candidates) > 128:
        return {}
    operations = {}
    parsed = {}
    delegated = []
    for fn in candidates:
        source = read(fn)
        if source is None:
            return {}
        body = definition(source, fn.function_name, PurePosixPath(fn.file_path).suffix)
        parsed[fn.function_id] = body
        if op := rounding_operation(body):
            operations[fn.function_id] = IndexedRounding(fn, op[0])
        elif target := rounding_callee(body):
            delegated.append((fn, target))
    if delegated:
        calls = local_helper_calls(functions, edges)
        for fn, target in delegated:
            helper = next((h for h in calls.get(fn.function_id, {}).values() if h.function_name == target), None)
            if helper is None and module_helper:
                helper = module_helper(fn, target)
            binding = helper if isinstance(helper, RustHelperCall) else None
            if binding:
                helper = binding.target
            if helper is None or helper.end_line - helper.start_line > 32:
                continue
            if helper.function_id not in parsed:
                parsed[helper.function_id] = definition(read(helper), helper.function_name, ".rs")
            body = parsed[helper.function_id]
            if op := _delegated_operation(parsed[fn.function_id], replace(binding, target=body) if binding else body):
                operations[fn.function_id] = IndexedRounding(fn, op[0], helper)
    return operations


def rounding_groups(left, right):
    def by_kind(index):
        grouped = defaultdict(list)
        for entry in index.values():
            if entry.kind != "next_boundary":
                grouped[entry.kind].append(entry.function)
        return grouped
    a, b = by_kind(left), by_kind(right)
    for k in sorted(a.keys() & b.keys()):
        if all(any(_ROUND_NAME.fullmatch(fn.function_name) for fn in group) for group in (a[k], b[k])):
            yield a[k], b[k]


def rounding_ambiguity(definitions, helpers=None):
    operations = [rounding_operation(fn, helper) for fn, helper in
                  zip(definitions, helpers or [None] * len(definitions), strict=True)]
    if not operations or not all(operations) or len({op[0] for op in operations}) != 1:
        return None
    if operations[0][0] == "ceil_div":
        return "这些定义都计算向上取整的商。仅凭这项运算无法确定唯一的函数对应关系。"
    if operations[0][0] == "align_up":
        return "这些定义都在对齐粒度为二次幂且运算可表示时向上对齐正地址。仅凭这项运算无法确定唯一的函数对应关系。"
    return None
