"""Locate a free Rust function through an explicit child module in the fixed snapshot."""

import json
from pathlib import Path, PurePosixPath
import re
import subprocess

from ..analysis.rounding import RustHelperCall

_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_CHILD = re.compile(rf"(?:self::)?({_NAME})::({_NAME})")


def _declares_child(facts, name):
    return facts and [m["external"] for m in facts["modules"] if m["name"] == name] == [True]


def _module_target(facts, spelling):
    """Resolve a direct child path, or its unique name introduced by a use item."""
    direct = _CHILD.fullmatch(spelling)
    if direct and _declares_child(facts, direct[1]):
        if any(b and b["name"] == direct[1] for b in facts["imports"]):
            return None
        return (direct[1], direct[2], None)
    parts = spelling.removeprefix("self::").split("::")
    if len(parts) > 2:
        return None
    name = parts[0]
    if len(parts) == 1 and any(fn["name"] == name for fn in facts["functions"]):
        return None
    if any(m["name"] == name for m in facts["modules"]) or None in facts["imports"]:
        return None
    bindings = [b for b in facts["imports"] if b["name"] == name]
    if len(bindings) != 1 or not bindings[0]["path"].startswith("self::"):
        return None
    binding, = bindings
    target = _CHILD.fullmatch("::".join([binding["path"], *parts[1:]]))
    if target and _declares_child(facts, target[1]):
        return target[1], target[2], binding["line"]
    return None


class RustModuleHelpers:
    def __init__(self, read_blob, functions):
        self.read_blob = read_blob
        self.functions = functions
        self._cache = {}

    def _facts(self, path):
        if path not in self._cache:
            self._cache[path] = None
            blob = self.read_blob(path)
            if blob and len(blob) <= 2 * 1024 * 1024:
                try:
                    proc = subprocess.run(
                        ["node", str(Path(__file__).with_name("rust_syntax.cjs"))],
                        input=json.dumps([blob.decode("utf-8")]).encode(), capture_output=True, timeout=15,
                    )
                    if proc.returncode == 0:
                        self._cache[path], = json.loads(proc.stdout)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    pass
        return self._cache[path]

    def find(self, caller, spelling):
        call = self.resolve(caller, spelling)
        return call.target if call else None

    def resolve(self, caller, spelling):
        path = PurePosixPath(caller.file_path)
        if (not spelling or caller.start_byte is None or path.suffix != ".rs"
                or path.is_absolute() or ".." in path.parts):
            return None
        facts = self._facts(caller.file_path)
        if not facts or [f["start"] for f in facts["functions"] if f["name"] == caller.function_name] != [caller.start_byte]:
            return None
        target = _module_target(facts, spelling)
        if not target:
            return None
        module, symbol, line = target
        directory = path.parent
        if path.name not in {"lib.rs", "main.rs", "mod.rs"}:
            # An ordinary .rs file may itself be a custom crate root. Require a
            # parent module declaration before looking below its stem.
            directory = path.with_suffix("")
            if self.read_blob(str(directory / "mod.rs")) is not None or not any(
                _declares_child(self._facts(str(path.parent / parent)), path.stem)
                for parent in ("lib.rs", "main.rs", "mod.rs")
            ):
                return None
        paths = [str(directory / f"{module}.rs"), str(directory / module / "mod.rs")]
        if not any((p, symbol) in self.functions for p in paths):
            return None
        present = [p for p in paths if self.read_blob(p) is not None]
        if len(present) != 1:
            return None
        target_path, = present
        target_facts = self._facts(target_path)
        if not target_facts:
            return None
        entries = [f for f in target_facts["functions"] if f["name"] == symbol]
        if len(entries) != 1 or entries[0]["start"] is None or not entries[0]["visible"]:
            return None
        indexed = [fn for fn in self.functions.get((target_path, symbol), ())
                   if fn.start_byte == entries[0]["start"] and fn.parse_status in (None, "ok")]
        if len(indexed) != 1:
            return None
        return RustHelperCall(indexed[0], spelling, f"self::{module}::{symbol}", caller.file_path, line)
