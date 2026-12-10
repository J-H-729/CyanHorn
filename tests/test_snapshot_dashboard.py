import unittest
from unittest.mock import Mock

from osinsight.analysis.snapshot_dashboard import SnapshotDashboard


class SnapshotDashboardTests(unittest.TestCase):
    def dashboard(self, functions, calls):
        loader = Mock()
        tables = {"functions": functions, "call_edges": calls, "commits": [], "files": []}
        loader.iter_snapshot.side_effect = lambda project, commit, table: iter(tables[table])
        return SnapshotDashboard(loader, "project", "revision")

    def test_folded_matrix_keeps_direction_multiplicity_and_internal_calls(self):
        functions = [
            {"function_id": str(i), "function_name": "run", "file_path": f"mod{i}/run.c",
             "start_line": 3, "end_line": 8}
            for i in range(8)
        ]

        def edge(source, target, resolution="resolved"):
            return {"caller_id": source, "callee_id": target, "resolution": resolution}

        index = self.dashboard(functions, [
            edge("7", "0"), edge("7", "0"), edge("0", "6"), edge("7", "7"),
            edge("0", "7", "ambiguous"), edge("0", None), edge("unknown", "0"),
        ])
        self.assertEqual(index.stats["calls"], 7)
        self.assertEqual(index.stats["internal"], 4)
        self.assertEqual(sum(map(sum, index.matrix)), 4)
        self.assertEqual(index.groups[-1], {"name": None, "count": 3})
        self.assertEqual((index.matrix[-1][0], index.matrix[0][-1], index.matrix[-1][-1]), (2, 1, 1))

        graph = index.neighborhood(7)
        self.assertEqual(graph["center"]["path"], "mod7/run.c")
        self.assertEqual(graph["recursive"], 1)
        self.assertEqual(graph["outgoing_total"], 1)
        self.assertEqual([(n["id"], n["weight"]) for n in graph["outgoing"]], [(0, 2)])

    def test_empty_snapshot(self):
        index = self.dashboard([], [])
        self.assertEqual(index.favorites, [])
        self.assertEqual(index.groups, [])
        self.assertEqual(index.matrix, [])
        self.assertEqual(index.stats["functions"], 0)
