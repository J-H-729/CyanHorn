"""Classify indexed paths without changing the paths used to read Git blobs."""

from functools import lru_cache


@lru_cache(maxsize=32768)
def source_scope(path: str) -> str:
    parts = path.lower().replace("\\", "/").split("/")
    if any(part in {"vendor", "third_party", "third-party", "thirdparty", "dependencies", "dependency",
                    "node_modules", "musl", "libc", "lwip"} for part in parts):
        return "dependencies"
    if any(part in {"test", "tests", "bench", "benches", "examples"} for part in parts):
        return "tests"
    if any(part in {"build", "target"} or (part.startswith(".") and part != ".") for part in parts):
        return "build"
    return "project"


def auxiliary_source(path: str) -> bool:
    return source_scope(path) != "project"
