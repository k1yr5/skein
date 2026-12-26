"""Tests for JSON, Mermaid, and Graphviz DOT exports."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import copy_sample, project_env, run_cli

from skein.export import export_dot, export_graph, export_json, export_mermaid
from skein.indexer import index_repo
from skein.queries import Graph


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = copy_sample(Path(cls._tmp.name) / "sample")
        cls.result = index_repo(cls.root)
        cls.db = Path(cls.result["db"])
        cls.graph = Graph(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_json_export_structure_and_unresolved_edges(self):
        text = export_json(self.graph)
        payload = json.loads(text)
        self.assertEqual(payload["format"], "skein-graph")
        self.assertEqual(payload["schema_version"], "1")
        self.assertEqual(payload["skein_version"], "0.1.0")
        self.assertEqual(payload["stats"]["files"], 17)
        self.assertEqual(payload["stats"]["nodes"], 74)
        self.assertEqual(payload["stats"]["edges"], 128)
        self.assertEqual(len(payload["files"]), 17)
        self.assertEqual(len(payload["nodes"]), 74)
        self.assertEqual(len(payload["edges"]), 128)
        self.assertTrue(all("hash" in row and "lang" in row for row in payload["files"]))
        # Required fields are present in the documented order.
        node = payload["nodes"][0]
        self.assertEqual(
            list(node.keys()),
            ["id", "kind", "name", "qualified_name", "file", "line_start", "line_end", "lang"],
        )
        # Every edge has the required fields; unresolved edges keep dst:null + target.
        unresolved = [edge for edge in payload["edges"] if edge.get("dst") is None]
        self.assertEqual(len(unresolved), 16)
        for edge in unresolved:
            self.assertEqual(edge["resolution"], "unresolved")
            self.assertIn("target", edge)
            self.assertTrue(edge["target"])
        for edge in payload["edges"]:
            for field in ("src", "dst", "kind", "file", "line", "resolution"):
                self.assertIn(field, edge)
            self.assertIn(edge["resolution"], ("exact", "name_match", "unresolved"))
            if edge["dst"] is None:
                self.assertEqual(edge["resolution"], "unresolved")
        # Node ids referenced by edges exist (when resolved).
        ids = {node["id"] for node in payload["nodes"]}
        for edge in payload["edges"]:
            self.assertIn(edge["src"], ids)
            if edge["dst"] is not None:
                self.assertIn(edge["dst"], ids)
        # Deterministic.
        self.assertEqual(text, export_json(self.graph))
        self.assertEqual(text, export_graph(self.graph, "json"))

    def test_mermaid_export(self):
        text = export_mermaid(self.graph)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("%% skein graph: 74 nodes, 112 edges"))
        self.assertEqual(lines[1], "flowchart LR")
        for kind, color in (
            ("function", "#34d399"),
            ("method", "#a78bfa"),
            ("class", "#f59e0b"),
            ("struct", "#fb7185"),
            ("trait", "#f472b6"),
            ("module", "#38bdf8"),
            ("doc", "#94a3b8"),
        ):
            self.assertIn(f"classDef {kind} fill:{color}", text)
        self.assertRegex(text, r'n_[0-9a-f]{16}\["<b>main</b>')
        self.assertIn('"', text)
        self.assertIn("-->|calls|", text)
        self.assertIn("-->|imports|", text)
        self.assertIn("-->|inherits|", text)
        self.assertIn("calls (name_match)", text)
        # Only resolved edges (112) are drawn, and no unresolved placeholder is used as a target.
        self.assertEqual(text.count("-->|"), 112)
        # Every line with classDef is balanced; deterministic.
        self.assertEqual(text, export_mermaid(self.graph))

    def test_mermaid_limit(self):
        text = export_mermaid(self.graph, limit=5)
        self.assertIn("limited to 5 nodes; graph has 74", text.splitlines()[0])
        node_lines = [line for line in text.splitlines() if re.search(r":::(file|module|class|function|method|struct|trait|doc)$", line)]
        self.assertEqual(len(node_lines), 5)
        self.assertLess(text.count("-->|"), 112)

    def test_dot_export(self):
        text = export_dot(self.graph)
        self.assertTrue(text.startswith("digraph skein {"))
        self.assertTrue(text.rstrip().endswith("}"))
        self.assertIn('graph [rankdir=LR', text)
        self.assertIn('"n_', text)
        self.assertIn('fillcolor="#34d399"', text)  # function
        self.assertIn('fillcolor="#38bdf8"', text)  # module
        self.assertIn("->", text)
        self.assertIn('label="calls"', text)
        self.assertIn("calls (name_match)", text)
        # Every node id is a quoted n_<16 hex> identifier; edge count matches resolved edges.
        node_ids = re.findall(r'^  "(n_[0-9a-f]{16})" \[label=', text, re.M)
        self.assertEqual(len(node_ids), 74)
        edge_lines = [line for line in text.splitlines() if " -> " in line]
        self.assertEqual(len(edge_lines), 112)
        for target in node_ids[:10]:
            self.assertIn(f'"{target}"', text)
        # Graphviz newline escapes are not double-escaped.
        self.assertIn("\\n", text)
        self.assertNotIn("\\\\n", text)
        self.assertEqual(text, export_dot(self.graph))

    def test_dot_limit(self):
        text = export_dot(self.graph, limit=4)
        node_ids = re.findall(r'^  "(n_[0-9a-f]{16})" \[label=', text, re.M)
        self.assertEqual(len(node_ids), 4)
        self.assertIn("limited to 4 nodes; graph has 74 nodes", text)

    def test_cli_export_stdout_and_out_file(self):
        proc = run_cli(["export", "--format", "json"], self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["stats"]["nodes"], 74)
        self.assertEqual(len(payload["nodes"]), 74)

        alias = run_cli(["export", "--json"], self.root)
        self.assertEqual(alias.returncode, 0, alias.stderr)
        self.assertEqual(json.loads(alias.stdout)["format"], "skein-graph")

        for fmt, out_name, needle in (
            ("mermaid", "graph.mmd", "flowchart LR"),
            ("dot", "graph.dot", "digraph skein {"),
        ):
            target = self.root / out_name
            proc = run_cli(["export", "--format", fmt, "--out", str(target), "--limit", "8"], self.root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Wrote", proc.stdout)
            content = target.read_text(encoding="utf-8")
            self.assertIn(needle, content)
            self.assertIn("limited to", content)

        mermaid = run_cli(["export", "--format", "mermaid"], self.root)
        self.assertEqual(mermaid.returncode, 0, mermaid.stderr)
        self.assertTrue(mermaid.stdout.startswith("%% skein graph:"))
        dot = run_cli(["export", "--format", "dot", "--limit", "3"], self.root)
        self.assertEqual(dot.returncode, 0, dot.stderr)
        self.assertEqual(len(re.findall(r'^  "n_[0-9a-f]{16}" \[label=', dot.stdout, re.M)), 3)

        bad = run_cli(["export", "--format", "yaml"], self.root)
        self.assertEqual(bad.returncode, 2)

    def test_cli_export_exits_quietly_when_reader_closes_pipe(self):
        # `skein export | head` closes stdout early. That is not an error.
        proc = subprocess.Popen(
            [sys.executable, "-m", "skein", "export", "--format", "json"],
            cwd=str(self.root),
            env=project_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            proc.stdout.read(64)
            proc.stdout.close()
            stderr = proc.stderr.read().decode("utf-8", "replace")
        finally:
            if not proc.stderr.closed:
                proc.stderr.close()
        self.assertEqual(proc.wait(timeout=60), 0)
        self.assertEqual(stderr, "")


if __name__ == "__main__":
    unittest.main()
