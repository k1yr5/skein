"""Tests for the self-contained HTML viewer generator."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.helpers import copy_sample, index_files, run_cli

from skein.indexer import index_repo
from skein.queries import Graph
from skein.viz import build_viz_data, render_html, write_viewer

DATA_RE = re.compile(r'<script id="skein-data" type="application/json">(.*?)</script>', re.S)
JS_RE = re.compile(r'<script(?![^>]*application/json)[^>]*>(.*?)</script>', re.S)


def extract_data(html: str) -> dict:
    match = DATA_RE.search(html)
    if not match:
        raise AssertionError("embedded graph data script not found")
    return json.loads(match.group(1))


class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = copy_sample(Path(cls._tmp.name) / "sample")
        cls.result = index_repo(cls.root)
        cls.db = Path(cls.result["db"])
        cls.graph = Graph(cls.db)
        cls.out = Path(cls._tmp.name) / "graph.html"
        cls.summary = write_viewer(cls.db, cls.out, limit=1500)
        cls.html = cls.out.read_text(encoding="utf-8")
        cls.data = extract_data(cls.html)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_written_html_is_self_contained(self):
        self.assertTrue(self.out.is_file())
        self.assertEqual(self.summary["shown_nodes"], 74)
        self.assertEqual(self.summary["shown_edges"], 112)
        self.assertEqual(self.summary["total_nodes"], 74)
        self.assertEqual(self.summary["total_edges"], 128)
        self.assertFalse(self.summary["truncated"])
        self.assertEqual(self.summary["bytes"], self.out.stat().st_size)
        self.assertTrue(self.html.startswith("<!DOCTYPE html>"))
        # No network dependencies of any kind (no CDN, fonts, scripts, or images).
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertNotIn("//cdn", self.html)
        self.assertIsNone(re.search(r"<script[^>]+\bsrc\s*=", self.html, re.I))
        self.assertIsNone(re.search(r"<link[^>]+\bhref\s*=", self.html, re.I))
        self.assertNotIn("@import", self.html)
        self.assertNotIn("fetch(", self.html)
        self.assertNotIn("XMLHttpRequest", self.html)
        # Required UI pieces are present.
        self.assertIn("<canvas id=\"canvas\"", self.html)
        self.assertIn('id="search"', self.html)
        self.assertIn("Search symbols", self.html)
        self.assertIn('id="legend"', self.html)
        self.assertIn("Filter nodes by kind", self.html)
        self.assertIn('id="details"', self.html)
        self.assertIn("Copy file:line", self.html)
        self.assertIn("requestAnimationFrame", self.html)
        self.assertIn("solveRepulsion", self.html)
        self.assertIn("buildTree", self.html)
        self.assertNotIn("__SKEIN_DATA_JSON__", self.html)
        self.assertNotIn("__SKEIN_VERSION__", self.html)
        self.assertNotIn("__SKEIN_STATS_JSON__", self.html)
        # Side panel and drawing code reference edges, resolutions, and file:line.
        for token in ("unresolved", "name_match", "exact", "resolution", "edge.file", "line_start", "visibleKinds"):
            self.assertIn(token, self.html)

    def test_embedded_graph_data_matches_index(self):
        meta = self.data["meta"]
        self.assertEqual(meta["total_nodes"], 74)
        self.assertEqual(meta["shown_nodes"], 74)
        self.assertFalse(meta["truncated"])
        self.assertEqual(meta["limit"], 1500)
        self.assertEqual(len(self.data["nodes"]), 74)
        self.assertEqual(len(self.data["edges"]), 112)
        self.assertEqual(meta["shown_edges"], 112)
        ids = {node["id"] for node in self.data["nodes"]}
        for node in self.data["nodes"]:
            for field in ("id", "kind", "name", "qualified_name", "file", "line_start", "line_end", "lang", "degree"):
                self.assertIn(field, node)
        for edge in self.data["edges"]:
            self.assertIn(edge["src"], ids)
            self.assertIn(edge["dst"], ids)
            self.assertIsNotNone(edge["dst"])
            for field in ("src", "dst", "kind", "file", "line", "resolution"):
                self.assertIn(field, edge)
        for unresolved in self.data["unresolved"]:
            self.assertEqual(unresolved["resolution"], "unresolved")
            self.assertIn(unresolved["src"], ids)
            self.assertIn("target", unresolved)
            self.assertIn("file", unresolved)
            self.assertIn("line", unresolved)
        self.assertEqual(len(self.data["unresolved"]), 16)
        # Every kind present has a color and is listed for the filter legend.
        self.assertEqual(
            set(meta["kinds"]),
            {"file", "module", "class", "function", "method", "struct", "trait", "doc"},
        )
        for kind in meta["kinds"]:
            self.assertIn(f"{kind}: '#", self.html)

    def test_limit_truncates_and_warns(self):
        out = Path(self._tmp.name) / "small.html"
        summary = write_viewer(self.db, out, limit=5)
        html = out.read_text(encoding="utf-8")
        data = extract_data(html)
        self.assertEqual(summary["shown_nodes"], 5)
        self.assertEqual(summary["total_nodes"], 74)
        self.assertTrue(summary["truncated"])
        self.assertTrue(data["meta"]["truncated"])
        self.assertEqual(len(data["nodes"]), 5)
        self.assertEqual(len(data["edges"]), data["meta"]["shown_edges"])
        ids = {node["id"] for node in data["nodes"]}
        for edge in data["edges"]:
            self.assertIn(edge["src"], ids)
            self.assertIn(edge["dst"], ids)
        for unresolved in data["unresolved"]:
            self.assertIn(unresolved["src"], ids)
        # The banner is filled in by the inline JS from data.meta; verify both sides.
        self.assertEqual(data["meta"]["limit"], 5)
        self.assertIn("Showing ", html)
        self.assertIn("truncBanner.classList.add('visible')", html)
        self.assertIn("trunc-text", html)

    def test_generation_is_deterministic_and_cli_works(self):
        first = render_html(build_viz_data(self.graph, 1500))
        second = render_html(build_viz_data(Graph(self.db), 1500))
        self.assertEqual(first, second)
        self.assertEqual(self.html, first)

        out = self.root / "viewer-cli.html"
        proc = run_cli(["viz", "--out", str(out), "--limit", "20", "--json"], self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["shown_nodes"], 20)
        self.assertEqual(payload["total_nodes"], 74)
        self.assertTrue(payload["truncated"])
        self.assertTrue(out.is_file())
        self.assertEqual(len(extract_data(out.read_text(encoding="utf-8"))["nodes"]), 20)

        text = run_cli(["viz", "--out", str(out), "--limit", "10"], self.root)
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("Wrote", text.stdout)
        self.assertIn("10/74 nodes", text.stdout)
        self.assertIn("truncated", text.stdout.lower())

        bad = run_cli(["viz", "--out", str(out), "--limit", "0"], self.root)
        self.assertEqual(bad.returncode, 2)

    def test_embedded_json_cannot_break_out_of_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, result = index_files(
                {
                    "README.md": '# </script><script>alert("x")</script> VERSION_MARKER_XYZ\n\n[cfg](cfg.json)\n',
                    "cfg.json": '{"ok": true}\n',
                },
                Path(tmp) / "repo",
            )
            out = Path(tmp) / "xss.html"
            write_viewer(Path(result["db"]), out)
            html = out.read_text(encoding="utf-8")
            # The raw closing tag from the heading never appears unescaped in the data block.
            self.assertNotIn('</script><script>alert("x")</script>', html)
            self.assertEqual(html.count("</script>"), 2)
            self.assertEqual(html.count("<script"), 2)
            data = extract_data(html)
            doc = next(node for node in data["nodes"] if node["kind"] == "doc")
            self.assertEqual(doc["name"], '</script><script>alert("x")</script> VERSION_MARKER_XYZ')
            self.assertNotIn("__SKEIN_DATA_JSON__", html)

    def test_empty_repository_viewer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "empty"
            root.mkdir()
            result = index_repo(root)
            out = Path(tmp) / "empty.html"
            summary = write_viewer(Path(result["db"]), out)
            html = out.read_text(encoding="utf-8")
            data = extract_data(html)
            self.assertEqual(data["nodes"], [])
            self.assertEqual(data["edges"], [])
            self.assertEqual(summary["shown_nodes"], 0)
            self.assertFalse(summary["truncated"])
            self.assertIn("This graph is empty", html)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_viewer_javascript_parses_with_node(self):
        scripts = JS_RE.findall(self.html)
        self.assertEqual(len(scripts), 1)
        with tempfile.TemporaryDirectory() as tmp:
            script_path = Path(tmp) / "viewer.js"
            script_path.write_text(scripts[0], encoding="utf-8")
            proc = subprocess.run(
                ["node", "--check", str(script_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
