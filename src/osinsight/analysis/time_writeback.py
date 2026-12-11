"""Recognize straight-line Rust gettimeofday write-backs with verified operands."""

import re
from dataclasses import dataclass


_SYMBOLS = {"gettimeofday", "sys_gettimeofday"}
_IDENT = r"[A-Za-z_]\w*"
_TIME = rf"let (?:mut )?(?P<value>{_IDENT}) = (?P<borrow>& )?(?P<clock>get_timeval|TimeVal :: now) \( \) ; "
_WRITER = re.compile(
    _TIME + rf"let (?:mut )?(?P<writer>{_IDENT}) = UserBufferWriter :: new \( (?P<dest>{_IDENT}) , "
    r"(?:core :: mem :: )?size_of :: < TimeVal > \( \) \) \? ; "
    r"(?P=writer) \. copy_one_to_user \( & (?P=value) , 0 \) ; Ok \( 0 \) }"
)
_GUARDED_COPY = re.compile(
    rf"if ! (?P<dest>{_IDENT}) \. is_null \( \) {{ let (?P<token>{_IDENT}) = current_user_token \( \) ; "
    + _TIME + r"copy_to_user \( (?P=token) , (?P=value) , (?P=dest) \) ; } (?:SUCCESS|0|Ok \( 0 \)) }"
)


@dataclass(frozen=True)
class TimeWriteback:
    operation: str
    boundary: str


def time_writeback(fn):
    if not fn or fn.language != ".rs" or fn.name not in _SYMBOLS:
        return None
    tokens = " ".join(re.findall(r"::|\w+|[^\w\s]", fn.body))
    writer = _WRITER.fullmatch(tokens)
    match = writer or _GUARDED_COPY.fullmatch(tokens)
    if not match or (writer and match["borrow"]):
        return None
    dest, value = match["dest"], match["value"]
    signature = " ".join(fn.signature)
    if not re.search(rf"\b{re.escape(dest)} : \* mut TimeVal (?=[,)])", signature):
        return None
    names = [name for name, _ in fn.parameters]
    locals_used = [value, match["writer"] if writer else match["token"]]
    if len(set(names + locals_used)) != len(names) + len(locals_used):
        return None
    clock = match["clock"].replace(" ", "") + "()"
    if writer:
        operation = f"{clock} 的结果 {value} 经 {match['writer']}.copy_one_to_user 写入 {dest}（偏移 0）"
        boundary = f"用 {dest} 创建 UserBufferWriter，构造失败时通过 ? 提前返回"
    else:
        operand = f"由 {value} 引用" if match["borrow"] else f"保存在 {value}"
        operation = f"{clock} 的结果{operand}，经 copy_to_user 写入 {dest}"
        boundary = f"仅在 {dest} 非空时写回，为空时跳过写回"
    for name in names:
        if name != dest and re.search(rf"\b{re.escape(name)} : \* mut TimeZone (?=[,)])", signature):
            if not re.search(rf"\b{re.escape(name)}\b", tokens):
                boundary += f"，时区参数 {name} 在函数体中未使用"
    return TimeWriteback(operation, f"{len(names)} 个形参，{boundary}")


def time_writeback_pair(left, right):
    if not left or not right or left.name not in _SYMBOLS or right.name not in _SYMBOLS:
        return None
    first, second = time_writeback(left), time_writeback(right)
    if first and second:
        return first, second
    return None
