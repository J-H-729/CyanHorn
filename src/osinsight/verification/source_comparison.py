"""Describe observable implementation details of an already verified function."""

import re

from ..analysis.function_context import definition
from ..schemas import CallEdge, FunctionInfo


def _copy_observation(fn):
    """Conservative observations on pointer assignments and adjacent counted loops."""
    if not fn or fn.language != ".c" or "#" in fn.body:
        return None
    body = fn.body
    forward = re.search(r"\*\s*(\w+)\s*\+\+\s*=\s*\*\s*(\w+)\s*\+\+\s*;", body)
    if forward:
        dst, src = map(re.escape, forward.groups())
        if re.search(rf"\*\s*--\s*{dst}\s*=\s*\*\s*--\s*{src}\s*;", body):
            return "同时出现递增和递减指针的复制语句"
    # The first loop must consume the same scalar tested by the second. Do not
    # generalize to branches, aliases, intervening resets or arbitrary loop bodies.
    match = re.fullmatch(
        r"\s*\w+\s+(?P<buf>\w+)\s*\[\s*(?P<n>\w+)\s*\]\s*;\s*\w+\s+(?P<i>\w+)\s*;"
        r"\s*for\s*\(\s*(?P=i)\s*=\s*0\s*;\s*(?P=n)\s*!=\s*0\s*;\s*(?P=n)\s*--\s*\)"
        r"\s*\{\s*(?P=buf)\s*\[\s*(?P=i)\s*\]\s*=\s*\*\s*(?P<src>\w+)\s*\+\+\s*;\s*\}"
        r"\s*for\s*\(\s*;\s*(?P=n)\s*!=\s*0\s*;\s*(?P=n)\s*--\s*\)"
        r"\s*\{\s*\*\s*(?P<dst>\w+)\s*\+\+\s*=\s*(?P=buf)\s*\[\s*(?P=i)\s*\]\s*;\s*\}\s*\}\s*",
        body,
    )
    if (match and len(set(match.groups())) == 5 and (match["n"], False) in fn.parameters
            and all((match[k], True) in fn.parameters for k in ("src", "dst"))):
        return (f"第一个循环正常退出时 {match['n']} 已为 0，紧接着的第二个循环仍要求 "
                f"{match['n']} != 0，因此跳过对 {match['dst']} 的写入")
    return None


def describe_implementation(function: FunctionInfo, fragment: bytes, calls: list[CallEdge]) -> dict:
    source = fragment.decode("utf-8", errors="replace")
    signature, _, body = source.partition("{")
    forward = re.fullmatch(r"\s*return\s+([a-zA-Z_]\w*)\s*\([\w\s,]*\)\s*;\s*}\s*", body)
    async_function = re.search(r"\basync\s+(?:unsafe\s+)?fn\s+" + re.escape(function.function_name) + r"\b", signature)
    span = function.end_line - function.start_line + 1
    summary = f"函数定义覆盖 {span} 行。"
    if forward:
        summary = f"函数体只有一条返回语句，直接返回 {forward[1]} 的调用结果。"
    elif async_function:
        summary = f"该函数声明为异步函数，定义覆盖 {span} 行。"
    constant = re.fullmatch(r"\s*return\s+(-?\d+|true|false)\s*;\s*}\s*", body)
    if not constant and re.search(r"\bfn\s+", signature):
        constant = re.fullmatch(r"\s*(-?\d+|true|false)\s*}\s*", body)
    if constant:
        summary = f"函数体直接返回常量 {constant[1]}。"

    lines = source.split("\n")
    samples = {}
    resolved_lines = []
    awaits = {}
    error_checks = {}
    for edge in sorted(calls, key=lambda item: item.start_line or 0):
        number = edge.start_line
        if number is None or not function.start_line <= number <= function.end_line or not edge.callee:
            continue
        line = lines[number - function.start_line].strip()
        # Compound call expressions may span several lines. Quote only source lines
        # containing the indexed spelling, and omit trace messages from the sample.
        if edge.callee not in line or edge.callee in {"debug", "info", "trace", "log", "warn"}:
            continue
        samples[number] = {"line": number, "text": line if len(line) <= 180 else line[:177] + "..."}
        if edge.resolution == "resolved":
            resolved_lines.append(number)
        if async_function:
            # Match a complete call before .await, rather than a chained adapter
            # such as map_err applied to the result of that call.
            name = re.escape(edge.callee)
            if re.search(name + r"\s*\((?:[^();]|\([^();]*\))*\)\s*\.\s*await\b", line):
                awaits[number] = edge.callee
            error = re.search(name + r"\s*\([^();]*\)\.ok_or\(([\w:]+)\)\?", line)
            if error:
                error_checks[number] = (edge.callee, error[1])
    anchors = []
    if error_checks:
        number = next(iter(error_checks))
        name, error_name = error_checks[number]
        summary += f"第 {number} 行检查 {name} 的返回值，缺少值时返回 {error_name}。"
        anchors.append(number)
    if awaits:
        number = next(reversed(awaits))
        summary += f"第 {number} 行等待 {awaits[number]} 的调用结果。"
        anchors.append(number)
    if not async_function and not forward and "{" in source:
        # Only recognize a leading loop after simple local initializers.
        # Matching from the opening brace excludes text inside comments.
        loop = re.match(r"\s*(?:\w+\s+\w+\s*=\s*\w+\s*;\s*)*(while)\s*\(([^{};\n]{1,110})\)\s*\{", body)
        if loop:
            number = function.start_line + signature.count("\n") + body.count("\n", 0, loop.start(1))
            summary += f"第 {number} 行的循环条件是 {loop[2].strip()}。"
    if len(samples) > 3:
        first, *_, last = samples
        choices = dict.fromkeys([*anchors, *resolved_lines[:1], first, last, *samples])
        samples = {number: samples[number] for number in sorted(list(choices)[:3])}
    result = {"summary": summary, "examples": list(samples.values())}
    if function.file_path.endswith(".c"):
        observation = _copy_observation(definition(fragment, function.function_name, ".c"))
        if observation:
            result["copy_observation"] = observation
            result["summary"] += observation + "。"
        # Recognize direct C declarations only. Complex declarators and typedefs need more context.
        declared = re.fullmatch(r"\s*(?:(?:static|inline|extern)\s+)*(void|char|short|int|long|float|double)"
                                r"\b\s*(\*)?\s*" + re.escape(function.function_name) +
                                r"\s*\([^(){};]*\)\s*", signature)
        if declared:
            result["declared_return"] = declared[1] + (" *" if declared[2] else "")
    if constant:
        result["return_literal"] = constant[1]
    # Require the entire body to consist of simple, indexed call statements.
    # A branch, nested expression, macro wrapper or extra statement falls outside this comparison.
    if re.fullmatch(r"(?:\s*[A-Za-z_]\w*\s*\(\s*\)\s*;){2,}\s*}\s*", body):
        order = re.findall(r"([A-Za-z_]\w*)\s*\(", body)
        if len(order) <= 8 and sorted(order) == sorted(edge.callee or "" for edge in calls):
            result["call_order"] = order
    return result
