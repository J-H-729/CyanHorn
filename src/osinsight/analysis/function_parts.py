"""Compare the use of a small integer helper with an expression in the peer entry point."""

import ast
from collections import Counter, defaultdict
import re


_INT = r"(?:0|[1-9][0-9]*)(?:[uU](?:[lL]{1,2})?|[ui](?:8|16|32|64|128|size))?"
_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Mod: "%",
        ast.LShift: "<<", ast.RShift: ">>", ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^"}
_SCALAR = re.compile(r"(?:(?:unsigned|signed)(?: (?:char|short|int|long))?|char|short|int|long|"
                     r"[ui](?:8|16|32|64|128|size)|u?int(?:8|16|32|64)_t)")


def integer_signature(fn):
    """Integer parameters and return type, preserving widths and signedness."""
    header = " ".join(fn.signature)
    before, marker, tail = header.partition(fn.name + " ( ")
    if not marker:
        return None
    left = before.rstrip()
    raw_params, _, result = tail.partition(" )")
    if fn.language == ".c":
        result = re.sub(r"^(?:(?:static|inline) )*", "", left)
        if not _SCALAR.fullmatch(result):
            return None
    else:
        if (not re.fullmatch(r"(?:pub(?: \( (?:crate|super|self) \))? )?(?:const )?fn", left)
                or not result.startswith(" - > ")):
            return None
        result = result[5:]
    types = []
    for part, (name, pointer) in zip(raw_params.split(" , "), fn.parameters):
        typ = part.removesuffix(" " + name) if fn.language == ".c" else part.removeprefix(name + " : ")
        if pointer or not _SCALAR.fullmatch(typ):
            return None
        types.append(typ)
    return tuple(types), result


def _expression(text, bindings, language):
    # Python's expression parser has the same precedence for the binary operators allowed
    # here. Quote integer tokens to retain their source spelling and suffix. No evaluation.
    if language == ".rs":
        text = re.sub(r"!(?!=)", "~", text)
    if len(text) > 1024 or not re.fullmatch(r"[\w\s()+*/%,&|^~<>-]+", text, re.ASCII):
        return None
    quoted = re.sub(r"\b" + _INT + r"\b", lambda m: repr(m[0]), text.strip())
    try:
        root = ast.parse("(" + quoted + ")", mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        return None
    if sum(1 for _ in ast.walk(root)) > 96:
        return None

    def term(node):
        if isinstance(node, ast.Name):
            return bindings.get(node.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(_INT, node.value):
            return node.value
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) in (1, 2) and not node.keywords:
            args, op = node.args, "call " + node.func.id
        elif isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            args, op = (node.left, node.right), _OPS[type(node.op)]
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            args, op = (node.operand,), "~"
        elif isinstance(node, ast.Tuple) and language == ".rs" and len(node.elts) >= 2:
            args, op = node.elts, "tuple"
        else:
            return None
        children = tuple(term(arg) for arg in args)
        return (op, *children) if None not in children else None

    return term(root)


def returned_expression(fn):
    bindings = {name: "$" + str(i) for i, (name, _) in enumerate(fn.parameters)}
    body = fn.body.strip()
    if fn.language == ".c":
        # A leading conditional assignment caps the parameter used by the final expression.
        guard = re.compile(r"if\s*\(\s*(" + _NAME + r")\s*([<>])\s*(" + _INT +
                           r")\s*\)\s*(?:\{\s*\1\s*=\s*\3\s*;\s*}|\1\s*=\s*\3\s*;)\s*")
        while match := guard.match(body):
            param, op, bound = match.groups()
            if param not in bindings or not isinstance(bindings[param], str):
                return None
            bindings[param] = ("min" if op == ">" else "max", bindings[param], bound)
            body = body[match.end():]
    direct = re.fullmatch(r"return\s+([^;{}]+);\s*}", body)
    if not direct and fn.language == ".rs":
        direct = re.fullmatch(r"([^;{}]+)}", body)
    if not direct:
        return None
    expr = direct[1].strip()
    clamp = re.fullmatch(r"(" + _NAME + r")\s*([<>])\s*(" + _INT + r")\s*\?\s*\3\s*:\s*\1", expr)
    if clamp and fn.language == ".c" and clamp[1] in bindings:
        return ("min" if clamp[2] == ">" else "max", bindings[clamp[1]], clamp[3])
    return _expression(expr, bindings, fn.language)


def _aligned_arguments(caller, peer, helper, operation):
    if not isinstance(caller, tuple) or not isinstance(peer, tuple):
        return
    if caller[0] == "call " + helper and len(caller) == 2:
        arg = caller[1]
        if isinstance(arg, str) and arg.startswith("$") and peer == (operation[0], arg, operation[2]):
            yield int(arg[1:])
    elif caller[0] == peer[0] and len(caller) == len(peer):
        for left, right in zip(caller[1:], peer[1:]):
            yield from _aligned_arguments(left, right, helper, operation)


def part_evidence(caller, peer, helper, *, extracted):
    if (not caller or not peer or not helper or caller.name != peer.name or caller.name == helper.name
            or not caller.language == peer.language == helper.language or len(helper.parameters) != 1):
        return None
    signature = integer_signature(caller)
    if signature is None or signature != integer_signature(peer):
        return None
    operation = returned_expression(helper)
    if (not isinstance(operation, tuple) or len(operation) != 3 or operation[1] != "$0"
            or operation[0] not in {*_OPS.values(), "min", "max"}
            or not isinstance(operation[2], str) or not re.fullmatch(_INT, operation[2])):
        return None
    args = list(_aligned_arguments(returned_expression(caller), returned_expression(peer), helper.name, operation))
    if len(args) != 1:
        return None
    pos = args[0]
    typ = signature[0][pos]
    if integer_signature(helper) != ((typ,), typ):
        return None
    arg = caller.parameters[pos][0]
    other = peer.parameters[pos][0]
    op, _, value = operation
    if op in {"min", "max"}:
        expr = f"对 {other} 设置{'上限' if op == 'min' else '下限'} {value}"
    else:
        expr = f"计算 {other} {op} {value}"
    factored, inline = ("待比作品", "历史作品") if extracted else ("历史作品", "待比作品")
    return (f"{factored}的 {caller.name} 调用 {helper.name}({arg})。"
            f"{inline}的同名入口在返回值的对应位置{expr}，与辅助函数的返回表达式相符。")


def local_helper_calls(functions, edges):
    """Only direct callees with an indexed definition in the caller's file."""
    by_id = {fn.function_id: fn for fn in functions}
    names = Counter((fn.file_path, fn.function_name) for fn in by_id.values())
    calls = defaultdict(dict)
    for edge in edges:
        if edge.resolution == "resolved":
            target = edge.callee_id
        elif edge.reason == "same_module_free_function" and len(edge.candidate_ids) == 1:
            target, = edge.candidate_ids
        else:
            continue
        caller = by_id.get(edge.caller_id)
        helper = by_id.get(target)
        if (caller and helper and caller.file_path == helper.file_path and caller.function_id != target
                and names[helper.file_path, helper.function_name] == 1
                and edge.callee == helper.function_name and caller.project_id == helper.project_id == edge.project_id
                and caller.commit_sha == helper.commit_sha == edge.commit_sha):
            calls[caller.function_id][target] = helper
    return calls
