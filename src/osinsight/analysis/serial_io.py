"""Source clues for single-character UART and console operations."""

import re


def serial_direction(name):
    spelling = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    match = re.fullmatch(r"(?:nb_)?(?:uart|serial|console)_?(putc(?:har)?|send|getc(?:har)?|recv)(?:_sync)?",
                         spelling)
    op = match[1] if match else spelling
    if op in {"putchar", "getchar"} or match:
        return "tx" if op in {"send", "putc", "putchar"} else "rx"
    return None


def _fifo_address(body, register):
    # A FIFO alias needs an explicit address calculation in the same definition.
    alias = re.search(r"(?:^|[;{}])\s*(?:volatile\s+)?\w+\s*\*\s*(\w+)\s*=\s*(?:\([\w\s]+\s*\*\s*\)\s*)?"
                      r"\(\s*[A-Za-z_]\w*\s*\+\s*" + register + r"\s*\)\s*;", body)
    if alias:
        name = re.escape(alias[1])
        rest = body[alias.end():]
        # Treat the alias as a register address only when every remaining use is a direct I/O argument.
        uses = re.findall(r"\b" + name + r"\b", rest)
        accesses = re.findall(r"\b(?:readl\s*\(\s*|writel\s*\(\s*\w+\s*,\s*)" + name + r"\s*\)", rest)
        if len(uses) == len(accesses):
            return name, rest
    return register, body


def _serial_transfer(fn, direction):
    body = fn.body
    if direction == "tx":
        if len(fn.parameters) != 1 or fn.parameters[0][1]:
            return None
        arg = re.escape(fn.parameters[0][0])
        # A single use in the body excludes reassignment or shadowing before the transfer.
        if len(re.findall(r"\b" + arg + r"\b", body)) != 1:
            return None
        if re.search(r"\bsbi_console_putchar\s*\(\s*" + arg + r"\s*\)\s*;", body):
            return "将形参传给 sbi_console_putchar"
        if re.search(r"\bWriteReg\s*\(\s*THR\s*,\s*" + arg + r"\s*\)\s*;", body):
            return "通过 WriteReg 将形参写入 THR"
        address, rest = _fifo_address(body, "UART_REG_TXFIFO")
        if re.search(r"\bwritel\s*\(\s*" + arg + r"\s*,\s*" + address + r"\s*\)\s*;", rest):
            return "通过 writel 将形参写入 UART_REG_TXFIFO 对应的发送 FIFO"
    elif not fn.parameters:
        for expr, clue in (
            (r"(?:\(\s*(?:unsigned\s+)?char\s*\)\s*)?sbi_console_getchar\s*\(\s*\)",
             "返回 sbi_console_getchar 的调用结果"),
            (r"ReadReg\s*\(\s*RHR\s*\)", "返回 ReadReg 从 RHR 读取的数据"),
        ):
            if re.search(r"\breturn\s+" + expr + r"\s*;", body):
                return clue
            if fn.language == ".rs" and re.fullmatch(r"\s*" + expr + r"\s*}\s*", body):
                return clue
        address, rest = _fifo_address(body, "UART_REG_RXFIFO")
        read = re.search(r"(?:^|[;{}])\s*\w+\s+(\w+)\s*=\s*readl\s*\(\s*" + address + r"\s*\)\s*;", rest)
        if read:
            value = re.escape(read[1])
            # A status test may precede the return. The returned bits must be data bits.
            tail = rest[read.end():]
            error_return = r"return\s+-?\d+\s*;"
            guard = (r"\s*if\s*\(\s*" + value + r"\s*&\s*\w+\s*\)\s*" +
                     r"(?:\{\s*" + error_return + r"\s*}|" + error_return + ")")
            if re.fullmatch("(?:" + guard + r")?\s*return\s+" + value +
                            r"\s*&\s*UART_RXFIFO_DATA\s*;\s*}\s*", tail):
                return "通过 readl 读取接收 FIFO 并返回 UART_RXFIFO_DATA 选取的数据位"
    return None


def serial_evidence(left, right, direction):
    first = _serial_transfer(left, direction)
    second = _serial_transfer(right, direction)
    if first and second:
        label = "发送单字符" if direction == "tx" else "接收单字符"
        return f"{label}。待比作品{first}，历史作品{second}。"
    return None
