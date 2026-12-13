"""Compare simple C/Rust definitions using only evidence present in their source."""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath

from .project_analysis import auxiliary_source
from .serial_io import serial_direction, serial_evidence
from .time_writeback import time_writeback_pair


_IDENT = r"[A-Za-z_]\w*"
_GENERIC = set("get set init new update run start stop make from into read write main default".split())
_TRIVIA = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\\n])+'""")


def _name_words(name):
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower().strip("_").split("_")


def opposite_actions(a, b):
    first, second = set(_name_words(a)), set(_name_words(b))
    left, right = first - second, second - first
    return any((x in left and y in right) or (y in left and x in right)
               for x, y in (("read", "write"), ("claim", "complete"), ("send", "recv"), ("send", "receive"),
                            ("get", "set"), ("lock", "unlock"), ("alloc", "free"), ("enable", "disable"),
                            ("acquire", "release")))


def _name_keys(name):
    if direction := serial_direction(name):
        return {"#serial_" + direction}
    words = _name_words(name)
    return {key for key in ("_".join(words), "_".join(words[1:]), "_".join(words[:-1]))
            if len(key) >= 4 and key not in _GENERIC}


def _related_names(first, second):
    if opposite_actions(first, second):
        return False
    if direction := serial_direction(first):
        return direction == serial_direction(second)
    keys = _name_keys(first) & _name_keys(second)
    return any("_" in key or key in {first.lower(), second.lower()} for key in keys)


@dataclass(frozen=True)
class Definition:
    name: str
    language: str
    parameters: tuple
    body: str
    signature: tuple


def definition(source, symbol, suffix):
    if suffix not in {".c", ".rs"} or not source or len(source) > 16384:
        return None
    text = source.decode("utf-8", "replace")
    # The small lexer deliberately skips raw strings, nested comments and preprocessor continuations.
    if re.search(r'\b(?:br|r)#*"|\\\r?\n|^\s*#\s*(?:if|define)|/\*(?:(?!\*/)[\s\S])*?/\*', text, re.M):
        return None
    # Leave a token for literals so a string argument cannot become an empty argument list.
    text = _TRIVIA.sub(lambda m: " " if m[0].startswith("/") else " @ ", text)
    header, brace, body = text.partition("{")
    match = re.search(r"\b" + re.escape(symbol) + r"\s*\(([^()]*)\)", header)
    if not brace or not match:
        return None
    raw = match[1].strip()
    params = []
    if raw and not (suffix == ".c" and raw == "void"):
        for part in raw.split(","):
            if suffix == ".rs":
                param = re.fullmatch(r"\s*(?:mut\s+)?(" + _IDENT + r")\s*:\s*([&\w\s:*]+)\s*", part)
                if not param:
                    return None
                name, typ = param.groups()
            else:
                param = re.fullmatch(r"\s*([\w\s*]+?(?:\s|\*))(" + _IDENT + r")\s*", part)
                if not param:
                    return None
                typ, name = param.groups()
            params.append((name, "*" in typ or "&" in typ))
    return Definition(symbol, suffix, tuple(params), body, tuple(re.findall(r"\w+|[^\w\s]", header)))


def generic_name(name):
    return name.lower() in _GENERIC


def _return_shape(fn):
    # Only a literal, or an operation on a named scalar parameter and a literal.
    direct = re.fullmatch(r"\s*return\s+([^;{}]+);\s*}\s*", fn.body)
    if direct is None and fn.language == ".rs":
        direct = re.fullmatch(r"\s*([^;{}]+)}\s*", fn.body)
    if direct is None:
        return None
    match = re.fullmatch(r"(?:([A-Za-z_]\w*)\s*(<<|>>|[&|^*/%+\-])\s*)?"
                         r"(-?\d+|true|false)", direct[1].strip())
    if match:
        operand, operator, literal = match.groups()
        if operand is None or ((operand, False) in fn.parameters and literal not in {"true", "false"}):
            return operand, operator, "bool" if literal in {"true", "false"} else "int"
    return None


def generic_name_evidence(left, right):
    if (left and right and left.language == right.language and left.signature == right.signature
            and (shape := _return_shape(left)) is not None and shape == _return_shape(right)):
        operand, operator, literal = shape
        if operand is not None:
            return f"两侧声明一致，均直接返回形参 {operand} 与整数字面量进行 {operator} 运算的结果。"
        kind = "布尔" if literal == "bool" else "整数"
        return f"两侧声明一致，函数体均直接返回{kind}字面量。"
    return None


def _direct_comparison(fn):
    match = re.fullmatch(r"\s*(?:return\s+)?(\w+)\s*(<=|>=|<|>)\s*(\w+)\s*;?\s*}\s*", fn.body)
    names = [name for name, _ in fn.parameters]
    if not match or match[1] not in names or match[3] not in names:
        return None
    first, last = names.index(match[1]), names.index(match[3])
    return (last, match[2].replace(">", "<"), first) if ">" in match[2] else (first, match[2], last)


def context_evidence(left, right):
    if not left or not right or left.language != right.language or not _related_names(left.name, right.name):
        return None
    if direction := serial_direction(left.name):
        return serial_evidence(left, right, direction)
    if flow := time_writeback_pair(left, right):
        first, second = flow
        return f"两侧都读取当前时间并写回用户缓冲区。待比作品中，{first.operation}。历史作品中，{second.operation}。"
    if [p[1] for p in left.parameters] != [p[1] for p in right.parameters]:
        return None
    a, b = left.body, right.body
    calls = r"\b((?:[A-Za-z_]\w*::)+[A-Za-z_]\w*)\s*\("
    shared_calls = set(re.findall(calls, a)) & set(re.findall(calls, b))
    constants = r"\b[A-Z][A-Z_0-9]{2,}\b"
    shared_constants = (set(re.findall(constants, a)) & set(re.findall(constants, b))) - {"NULL", "TRUE", "FALSE"}
    if shared_calls:
        clue = "均出现调用 " + "、".join(sorted(shared_calls)[:3])
    elif shared_constants and all(re.search(r"[+/%]", fragment) for fragment in (a, b)):
        clue = "均出现常量名称 " + "、".join(sorted(shared_constants)[:3]) + "，以及加法、除法或取模运算符"
    elif all(re.search(r"\b(?:for|while)\s*\(", s) and re.search(r"\+\+|--|\+=", s) for s in (a, b)):
        clue = "均包含循环及递增、递减或累加操作"
    elif (predicate := _direct_comparison(left)) is not None and predicate == _direct_comparison(right):
        clue = "按相同的参数位置和大小关系直接返回比较结果"
    else:
        return None
    return f"两侧均有 {len(left.parameters)} 个形参。函数体{clue}。"


def source_context_pairs(left, right, read_left, read_right, limit):
    """Resolve only isolated name candidates, with a bounded number of verified blob reads."""
    def by_name(functions):
        index = defaultdict(list)
        for fn in functions:
            suffix = PurePosixPath(fn.file_path).suffix
            if suffix not in {".rs", ".c"} or auxiliary_source(fn.file_path):
                continue
            for key in _name_keys(fn.function_name):
                index[suffix, key].append(fn)
        return index

    a, b = by_name(left), by_name(right)
    possible = {}
    for key in sorted(a.keys() & b.keys()):
        if len(a[key]) == len(b[key]) == 1:
            first, last = a[key][0], b[key][0]
            if _related_names(first.function_name, last.function_name):
                possible[first.function_id, last.function_id] = (first, last)
    by_left, by_right = defaultdict(int), defaultdict(int)
    for first, last in possible:
        by_left[first] += 1
        by_right[last] += 1
    examined = 0
    for (first, last), (new_fn, old_fn) in possible.items():
        if by_left[first] != 1 or by_right[last] != 1:
            continue
        if examined >= 64 or limit <= 0:
            break
        examined += 1
        suffix = PurePosixPath(new_fn.file_path).suffix
        ldef = definition(read_left(new_fn), new_fn.function_name, suffix)
        rdef = definition(read_right(old_fn), old_fn.function_name, suffix)
        if context_evidence(ldef, rdef):
            yield new_fn, old_fn
            limit -= 1
