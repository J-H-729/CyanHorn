from __future__ import annotations

from collections import Counter, defaultdict

from ..data import KernPrismLoader
from .project_analysis import auxiliary_source, module_name


class SnapshotDashboard:
    """Compact, directed call index for one immutable project snapshot."""

    def __init__(self, loader: KernPrismLoader, project_id: str, commit: str):
        def records(table):
            return loader.iter_snapshot(project_id, commit, table)

        self.nodes = []
        ids = {}
        modules = Counter()
        files_with_functions = set()
        auxiliary = 0
        for row in records("functions"):
            extra = auxiliary_source(row["file_path"])
            auxiliary += extra
            module = module_name(row["file_path"] if extra else row.get("module_path") or row["file_path"])
            ids[row["function_id"]] = len(self.nodes)
            self.nodes.append(dict(id=len(self.nodes), name=row["function_name"], module=module,
                                   path=row["file_path"], start=row["start_line"], end=row["end_line"]))
            modules[module] += 1
            files_with_functions.add(row["file_path"])

        self.callers = defaultdict(Counter)
        self.callees = defaultdict(Counter)
        pairs = Counter()
        call_count = 0
        for edge in records("call_edges"):
            call_count += 1
            source = ids.get(edge.get("caller_id"))
            target = ids.get(edge.get("callee_id"))
            if edge.get("resolution") == "resolved" and source is not None and target is not None:
                self.callers[target][source] += 1
                self.callees[source][target] += 1
                pairs[self.nodes[source]["module"], self.nodes[target]["module"]] += 1

        # Keep both axes and all ribbons in the same order. Folding the tail
        # preserves every internal call, including calls within the same group.
        ranked = sorted(modules, key=lambda name: (-modules[name], name))
        self.modules = [{"name": name, "count": modules[name]} for name in ranked]
        groups = self.modules
        if len(groups) > 6:
            groups = [*groups[:5], {"name": None, "count": sum(group["count"] for group in groups[5:])}]
        group_ids = {group["name"]: i for i, group in enumerate(groups)}
        matrix = [[0] * len(groups) for _ in groups]
        for (source, target), weight in pairs.items():
            source_group = group_ids.get(source, len(groups) - 1)
            target_group = group_ids.get(target, len(groups) - 1)
            matrix[source_group][target_group] += weight

        commit_dates = [str(row.get("commit_date") or "")[:10] for row in records("commits")]
        self.stats = dict(files=sum(1 for _ in records("files")), functions=len(self.nodes),
                          modules=len(modules), auxiliary=auxiliary, calls=call_count, internal=sum(pairs.values()),
                          source_files=len(files_with_functions), commits=len(commit_dates),
                          last_commit=max(commit_dates, default=""))
        self.groups = groups
        self.matrix = matrix

        def connectivity(index):
            incoming = len(self.callers.get(index, ()))
            outgoing = len(self.callees.get(index, ()))
            return min(incoming, outgoing, 5), incoming + outgoing

        ranked_nodes = sorted(range(len(self.nodes)), key=connectivity, reverse=True)
        self.favorites = [self.nodes[index] for index in ranked_nodes[:20]]

    def neighborhood(self, index: int) -> dict:
        def neighbors(counts):
            return [{**self.nodes[key], "weight": weight}
                    for key, weight in counts.most_common(6) if key != index][:5]

        incoming = self.callers.get(index, Counter())
        outgoing = self.callees.get(index, Counter())
        return dict(center=self.nodes[index], incoming=neighbors(incoming), outgoing=neighbors(outgoing),
                    incoming_total=len(incoming) - int(index in incoming),
                    outgoing_total=len(outgoing) - int(index in outgoing), recursive=outgoing[index])
