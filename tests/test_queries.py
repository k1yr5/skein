"""Query-layer tests against the polyglot sample repository and CLI JSON output."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import copy_sample, index_files, run_cli

from skein.errors import QueryError
from skein.indexer import index_repo
from skein.queries import (
    Graph,
    render_callees,
    render_callers,
    render_file,
    render_find,
    render_impact,
    render_outline,
    render_path,
)


class SampleQueriesTests(unittest.TestCase):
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

    # ------------------------------------------------------------------ find
    def test_find_ranks_exact_and_fuzzy(self):
        data = self.graph.find("normalize")
        names = [item["qualified_name"] for item in data["results"]]
        self.assertEqual(names[:2], ["py.util.normalize_sku", "py.reporting.normalize_display"])
        self.assertEqual(data["count"], 2)
        self.assertGreater(data["results"][0]["score"], data["results"][1]["score"])
        for item in data["results"]:
            self.assertIn("score", item)
            self.assertIn("line_start", item)
            self.assertEqual(item["kind"], "function")

        exact = self.graph.find("py.util.normalize_sku")
        self.assertEqual(exact["results"][0]["qualified_name"], "py.util.normalize_sku")
        self.assertGreaterEqual(exact["results"][0]["score"], 1200)

        limited = self.graph.find("a", limit=3)
        self.assertEqual(limited["count"], 3)
        self.assertEqual(len(limited["results"]), 3)
        self.assertEqual(self.graph.find("zzzz_no_such_symbol_zzzz")["count"], 0)
        # Docs and files are searchable too.
        doc_hits = self.graph.find("sample repo")
        self.assertTrue(any(item["kind"] == "doc" and item["file"] == "README.md" for item in doc_hits["results"]))
        # Fuzzy subsequence still finds a symbol.
        fuzzy = self.graph.find("nsku")
        self.assertTrue(any(item["qualified_name"] == "py.util.normalize_sku" for item in fuzzy["results"]))

    # ------------------------------------------------------------------ callers / callees
    def test_callers(self):
        data = self.graph.callers("py.util.normalize_sku")
        self.assertEqual(data["symbol"]["qualified_name"], "py.util.normalize_sku")
        self.assertEqual(data["count"], 1)
        entry = data["callers"][0]
        self.assertEqual(entry["node"]["qualified_name"], "py.core.validate_order")
        self.assertEqual(entry["edge"]["kind"], "calls")
        self.assertEqual(entry["edge"]["resolution"], "exact")
        self.assertEqual(entry["edge"]["file"], "py/core.py")
        self.assertEqual(entry["edge"]["line"], 13)

        price_callers = self.graph.callers("py.core.price_order")
        self.assertEqual(
            sorted(item["node"]["qualified_name"] for item in price_callers["callers"]),
            ["py.app.main", "py.reporting.build_report"],
        )
        # Unique short name works; nested Rust calls resolve across files.
        rust = self.graph.callers("rust::service::checkout")
        self.assertEqual(rust["callers"][0]["node"]["qualified_name"], "rust::main")
        self.assertEqual(rust["callers"][0]["edge"]["resolution"], "exact")
        # No callers -> empty, not an error.
        self.assertEqual(self.graph.callers("ts/src/index.runAll")["count"], 0)

    def test_callees(self):
        data = self.graph.callees("py.core.price_order")
        self.assertEqual(data["count"], 2)
        by_target = {item["node"]["qualified_name"]: item for item in data["callees"]}
        self.assertEqual(by_target["py.core.validate_order"]["edge"]["resolution"], "exact")
        self.assertEqual(by_target["py.models.Order.total"]["edge"]["resolution"], "name_match")
        self.assertEqual(by_target["py.models.Order.total"]["edge"]["line"], 24)
        # TS: welcome constructs Greeter (exact) and calls its method by unique name.
        ts = self.graph.callees("ts/src/greeter.welcome")
        ts_map = {item["node"]["qualified_name"]: item["edge"]["resolution"] for item in ts["callees"]}
        self.assertEqual(ts_map.get("ts/src/greeter.Greeter"), "exact")
        self.assertEqual(ts_map.get("ts/src/greeter.Greeter.greet"), "name_match")
        greet = self.graph.callees("ts/src/greeter.Greeter.greet")
        greet_map = {item["node"]["qualified_name"]: item["edge"]["resolution"] for item in greet["callees"]}
        self.assertEqual(greet_map, {"ts/src/util.formatLabel": "exact"})
        # Rust trait method via self resolves exactly.
        rust = self.graph.callees("rust::service::Checkout::total")
        self.assertEqual(rust["callees"][0]["node"]["qualified_name"], "rust::service::Checkout::line_total")
        self.assertEqual(rust["callees"][0]["edge"]["resolution"], "exact")
        # Unresolved calls do not appear as callees; zero resolved is allowed.
        self.assertEqual(self.graph.callees("ts/src/util.formatLabel")["count"], 0)

    def test_selector_errors_and_ambiguity(self):
        with self.assertRaises(QueryError) as ctx:
            self.graph.callers("this_symbol_does_not_exist")
        self.assertIn("No symbol or node matches", str(ctx.exception))
        with self.assertRaises(QueryError) as ctx2:
            self.graph.callers("main")  # py.app.main and rust::main
        self.assertIn("ambiguous", str(ctx2.exception))
        self.assertIn("py.app.main", str(ctx2.exception))
        # Suffix and unique short names are accepted.
        self.assertEqual(self.graph.resolve_selector("app.main")["qualified_name"], "py.app.main")
        self.assertEqual(self.graph.resolve_selector("normalize_sku")["qualified_name"], "py.util.normalize_sku")
        node = self.graph.resolve_selector("py.util.normalize_sku")
        self.assertEqual(self.graph.resolve_selector(node["id"])["id"], node["id"])

    # ------------------------------------------------------------------ outline
    def test_outline(self):
        data = self.graph.outline("py/core.py")
        self.assertEqual(data["file"]["path"], "py/core.py")
        self.assertEqual(data["file"]["lang"], "python")
        qns = [node["qualified_name"] for node in data["nodes"]]
        self.assertEqual(
            qns,
            ["py.core", "py.core.ValidationError", "py.core.validate_order", "py.core.price_order"],
        )
        self.assertEqual(data["count"], 4)
        validate = next(node for node in data["nodes"] if node["name"] == "validate_order")
        self.assertEqual((validate["line_start"], validate["line_end"]), (11, 18))
        self.assertEqual(validate["kind"], "function")
        # Unique suffix resolution.
        self.assertEqual(self.graph.outline("core.py")["file"]["path"], "py/core.py")
        # Structs, traits, impl methods and inline trait method come from the Rust scanner.
        rust = self.graph.outline("rust/service.rs")
        rust_names = {(node["kind"], node["name"]) for node in rust["nodes"]}
        self.assertIn(("trait", "Priced"), rust_names)
        self.assertIn(("struct", "Checkout"), rust_names)
        self.assertIn(("method", "line_total"), rust_names)
        self.assertIn(("method", "total"), rust_names)
        self.assertIn(("function", "checkout"), rust_names)
        # TS module, functions, and arrow function.
        ts = self.graph.outline("ts/src/index.ts")
        self.assertEqual(
            [node["name"] for node in ts["nodes"]],
            ["index", "run", "shout", "runAll"],
        )
        self.assertEqual(self.graph.outline("index.ts")["file"]["path"], "ts/src/index.ts")
        # Doc outline.
        readme = self.graph.outline("README.md")
        self.assertEqual([node["kind"] for node in readme["nodes"]], ["doc"])
        self.assertEqual(readme["nodes"][0]["name"], "Skein sample repo")

    def test_outline_tree_and_renderers(self):
        data = self.graph.outline("py/models.py")
        tree = self.graph.outline_tree_lines("py/models.py")
        joined = "\n".join(tree)
        self.assertIn("class    Order  [py.models.Order]", joined)
        self.assertIn("method   total  [py.models.Order.total]", joined)
        # Methods are indented under their class (file > module > class > method).
        self.assertTrue(any(line.startswith("    method") for line in tree))
        text = render_outline(self.graph, data)
        self.assertIn("py/models.py", text)
        self.assertIn("py.models.Order.total", text)
        with self.assertRaises(QueryError):
            self.graph.outline("no_such_file.py")

    # ------------------------------------------------------------------ impact
    def test_impact_depths_and_explanations(self):
        d0 = self.graph.impact("py.util.normalize_sku", 0)
        self.assertEqual(d0["count"], 0)
        d1 = self.graph.impact("py.util.normalize_sku", 1)
        self.assertEqual([item["node"]["qualified_name"] for item in d1["impacted"]], ["py.core.validate_order"])
        d3 = self.graph.impact("py.util.normalize_sku", 3)
        by_name = {item["node"]["qualified_name"]: item for item in d3["impacted"]}
        self.assertEqual(
            set(by_name),
            {
                "py.core.validate_order",
                "py.core.price_order",
                "py.app.main",
                "py.reporting.build_report",
            },
        )
        self.assertEqual(by_name["py.core.validate_order"]["distance"], 1)
        self.assertEqual(by_name["py.core.price_order"]["distance"], 2)
        self.assertEqual(by_name["py.app.main"]["distance"], 3)
        self.assertEqual(by_name["py.reporting.build_report"]["distance"], 3)
        # Every impacted item explains its via edge including file:line and resolution.
        for item in d3["impacted"]:
            via = item["via"]
            self.assertEqual(via["kind"], "calls")
            self.assertEqual(via["resolution"], "exact")
            self.assertTrue(via["file"].endswith(".py"))
            self.assertGreater(via["line"], 0)
            self.assertEqual(via["dst"], item["via_node"]["id"])
        via_main = by_name["py.app.main"]["via"]
        self.assertEqual((via_main["file"], via_main["line"], via_main["kind"]), ("py/app.py", 9, "calls"))
        self.assertEqual(set(d3["by_distance"].keys()), {"1", "2", "3"})

        # Inheritance is a reverse dependency: changing a base class impacts subclasses.
        base = self.graph.impact("py.models.BaseEntity", 1)
        self.assertEqual([item["node"]["qualified_name"] for item in base["impacted"]], ["py.models.Order"])
        self.assertEqual(base["impacted"][0]["via"]["kind"], "inherits")
        self.assertEqual(base["impacted"][0]["via"]["resolution"], "exact")
        rust_trait = self.graph.impact("rust::service::Priced", 1)
        self.assertEqual([item["node"]["qualified_name"] for item in rust_trait["impacted"]], ["rust::service::Checkout"])
        self.assertEqual(rust_trait["impacted"][0]["via"]["kind"], "inherits")
        # Reverse imports work when the target is a module.
        module_impact = self.graph.impact("py.core", 1)
        self.assertEqual(
            sorted(item["node"]["qualified_name"] for item in module_impact["impacted"]),
            ["py.app", "py.reporting"],
        )
        self.assertTrue(all(item["via"]["kind"] == "imports" for item in module_impact["impacted"]))
        # References count as dependencies for docs (config.json is linked by README and $ref'ed by YAML).
        doc_impact = self.graph.impact("config.json", 1)
        self.assertEqual(
            sorted(item["node"]["file"] for item in doc_impact["impacted"]),
            ["README.md", "config.yaml"],
        )
        self.assertTrue(all(item["via"]["kind"] == "references" for item in doc_impact["impacted"]))
        self.assertTrue(all(item["via"]["resolution"] == "exact" for item in doc_impact["impacted"]))
        # A symbol nobody depends on has an empty impact set.
        leaf = self.graph.impact("ts/src/index.runAll", 3)
        self.assertEqual(leaf["count"], 0)
        with self.assertRaises(QueryError):
            self.graph.impact("py.util.normalize_sku", -1)

    # ------------------------------------------------------------------ path
    def test_path_bfs_explanations(self):
        data = self.graph.path("py.app.main", "py.util.normalize_sku")
        self.assertTrue(data["found"])
        self.assertEqual(data["hops"], 3)
        self.assertEqual(
            [node["qualified_name"] for node in data["nodes"]],
            [
                "py.app.main",
                "py.core.price_order",
                "py.core.validate_order",
                "py.util.normalize_sku",
            ],
        )
        kinds = [step["edge"]["kind"] for step in data["steps"]]
        self.assertEqual(kinds, ["calls", "calls", "calls"])
        self.assertEqual(
            [(step["edge"]["file"], step["edge"]["line"], step["edge"]["resolution"]) for step in data["steps"]],
            [("py/app.py", 9, "exact"), ("py/core.py", 23, "exact"), ("py/core.py", 13, "exact")],
        )
        for step in data["steps"]:
            self.assertEqual(step["edge"]["src"], step["from"]["id"])
            self.assertEqual(step["edge"]["dst"], step["to"]["id"])

        # Direct call is preferred over the longer call chain.
        direct = self.graph.path("py.app.main", "py.core.price_order")
        self.assertEqual(direct["hops"], 1)
        self.assertEqual(direct["edges"][0]["line"], 9)

        # Import-only path across modules; calls/imports are both allowed edge kinds.
        imports = self.graph.path("py.app", "py.util")
        self.assertTrue(imports["found"])
        self.assertEqual(imports["hops"], 2)
        self.assertTrue(all(step["edge"]["kind"] == "imports" for step in imports["steps"]))

        # Multi-hop cross-file TS path (run -> Greeter.greet -> formatLabel, 2 hops).
        ts = self.graph.path("ts/src/index.run", "ts/src/util.formatLabel")
        self.assertTrue(ts["found"])
        self.assertEqual(ts["hops"], 2)
        self.assertEqual(
            [n["qualified_name"] for n in ts["nodes"]],
            ["ts/src/index.run", "ts/src/greeter.Greeter.greet", "ts/src/util.formatLabel"],
        )
        self.assertEqual(ts["steps"][1]["edge"]["resolution"], "exact")

        # Rust path: main -> checkout -> Checkout::total -> line_total -> mul (4 hops).
        rust = self.graph.path("rust::main", "rust::math::mul")
        self.assertTrue(rust["found"])
        self.assertEqual(rust["hops"], 4)
        self.assertEqual(rust["nodes"][-1]["qualified_name"], "rust::math::mul")
        self.assertTrue(self.graph.path("rust::main", "rust::math::add")["hops"] == 1)

        # Same node = zero hops.
        same = self.graph.path("py.app.main", "py.app.main")
        self.assertTrue(same["found"])
        self.assertEqual(same["hops"], 0)
        self.assertEqual(len(same["nodes"]), 1)
        self.assertEqual(same["steps"], [])

        # No path: Python entry point cannot reach a TypeScript function.
        none = self.graph.path("py.app.main", "ts/src/index.run")
        self.assertFalse(none["found"])
        self.assertEqual(none["hops"], 0)
        self.assertEqual(none["nodes"], [])
        self.assertEqual(none["steps"], [])

    # ------------------------------------------------------------------ file
    def test_file_info_imports_symbols_and_importers(self):
        data = self.graph.file_info("py/core.py")
        self.assertEqual(data["file"]["path"], "py/core.py")
        self.assertEqual(
            [node["qualified_name"] for node in data["symbols"]],
            ["py.core", "py.core.ValidationError", "py.core.validate_order", "py.core.price_order"],
        )
        targets = [(item["target_name"], item["edge"]["resolution"], item["edge"]["line"]) for item in data["imports"]]
        self.assertEqual(targets, [("py.models", "exact", 3), ("py.util", "exact", 4)])
        self.assertEqual(
            sorted((item["node"]["qualified_name"], item["edge"]["line"]) for item in data["imported_by"]),
            [("py.app", 3), ("py.reporting", 3)],
        )
        # Unresolved imports are included with a target label.
        util = self.graph.file_info("py/util.py")
        external = [item for item in util["imports"] if item["edge"]["resolution"] == "unresolved"]
        self.assertEqual([(item["edge"]["kind"], item["target_name"], item["edge"]["line"]) for item in external], [("imports", "re", 3)])
        self.assertIsNone(external[0]["target"])
        # Documentation files expose their doc node and references, not imports.
        doc = self.graph.file_info("README.md")
        self.assertEqual([node["kind"] for node in doc["symbols"]], ["doc"])
        self.assertEqual(doc["imports"], [])

    def test_text_renderers_are_informative(self):
        self.assertIn("normalize_sku", render_find(self.graph.find("normalize")))
        self.assertIn("py/core.py:13", render_callers(self.graph.callers("normalize_sku")))
        self.assertIn("Order.total", render_callees(self.graph.callees("price_order")))
        self.assertIn("d1", render_impact(self.graph.impact("normalize_sku", 2)))
        outlined = render_outline(self.graph, self.graph.outline("py/core.py"))
        self.assertIn("py.core.price_order", outlined)
        text_path = render_path(self.graph.path("py.app.main", "py.util.normalize_sku"))
        self.assertIn("3 hops", text_path)
        self.assertIn("explained by py/app.py:9", text_path)
        self.assertIn("No call/import path", render_path(self.graph.path("py.app.main", "ts/src/index.run")))
        file_text = render_file(self.graph.file_info("py/core.py"), self.graph)
        self.assertIn("Imports (2)", file_text)
        self.assertIn("Imported by (2)", file_text)


class FileResolutionTests(unittest.TestCase):
    def test_ambiguous_file_selector_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, result = index_files(
                {"a/util.py": "def a(): pass\n", "b/util.py": "def b(): pass\n"},
                Path(tmp) / "repo",
            )
            graph = Graph(Path(result["db"]))
            self.assertEqual(graph.outline("a/util.py")["file"]["path"], "a/util.py")
            with self.assertRaises(QueryError) as ctx:
                graph.outline("util.py")
            self.assertIn("ambiguous", str(ctx.exception))


class CliJsonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = copy_sample(Path(cls._tmp.name) / "sample")
        cls.result = index_repo(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _json(self, args, expect=0):
        proc = run_cli(args, self.root)
        self.assertEqual(proc.returncode, expect, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def test_all_queries_support_json(self):
        index = self._json(["index", "--json"])
        self.assertTrue(index["reused_index"])
        self.assertEqual(index["files_indexed"], 0)
        self.assertEqual(index["files_skipped"], index["files_scanned"])

        stats = self._json(["stats", "--json"])
        self.assertEqual(stats["files"], 17)
        self.assertEqual(stats["nodes"], 74)
        self.assertEqual(stats["edges"], 128)
        self.assertEqual(stats["nodes_by_kind"]["doc"], 3)
        self.assertEqual(stats["files_by_lang"]["python"], 6)

        found = self._json(["find", "normalize", "--json", "--limit", "5"])
        self.assertEqual(found["count"], 2)
        self.assertEqual(found["results"][0]["qualified_name"], "py.util.normalize_sku")

        callers = self._json(["callers", "py.util.normalize_sku", "--json"])
        self.assertEqual(callers["callers"][0]["node"]["qualified_name"], "py.core.validate_order")
        callees = self._json(["callees", "py.core.price_order", "--json"])
        self.assertEqual(callees["count"], 2)
        outline = self._json(["outline", "py/core.py", "--json"])
        self.assertEqual(outline["count"], 4)
        impact = self._json(["impact", "py.util.normalize_sku", "--depth", "3", "--json"])
        self.assertEqual(impact["count"], 4)
        self.assertEqual(impact["depth"], 3)
        path = self._json(["path", "py.app.main", "py.util.normalize_sku", "--json"])
        self.assertTrue(path["found"])
        self.assertEqual(path["hops"], 3)
        info = self._json(["file", "py/core.py", "--json"])
        self.assertEqual(len(info["imports"]), 2)
        self.assertEqual(len(info["imported_by"]), 2)

    def test_cli_text_and_exit_codes(self):
        proc = run_cli(["path", "py.app.main", "py.util.normalize_sku"], self.root)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Shortest call/import path", proc.stdout)
        self.assertIn("explained by py/core.py:23", proc.stdout)

        no_path = run_cli(["path", "py.app.main", "ts/src/index.run"], self.root)
        self.assertEqual(no_path.returncode, 1)
        self.assertIn("No call/import path", no_path.stdout)
        no_path_json = run_cli(["path", "py.app.main", "ts/src/index.run", "--json"], self.root)
        self.assertEqual(no_path_json.returncode, 1)
        self.assertFalse(json.loads(no_path_json.stdout)["found"])

        missing = run_cli(["callers", "nonexistent_symbol"], self.root)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("No symbol", missing.stderr)
        ambiguous = run_cli(["callees", "main"], self.root)
        self.assertEqual(ambiguous.returncode, 2)
        self.assertIn("ambiguous", ambiguous.stderr)

        stats_text = run_cli(["stats"], self.root)
        self.assertEqual(stats_text.returncode, 0)
        self.assertIn("skein graph stats", stats_text.stdout)
        self.assertIn("resolution: exact", stats_text.stdout)

    def test_watch_once_cli(self):
        proc = run_cli(["watch", "--once", "--json"], self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["reused_index"])
        text = run_cli(["watch", "--once"], self.root)
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("no changes", text.stdout)
        self.assertIn("nodes", text.stdout)

    def test_missing_database_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp)
            proc = run_cli(["stats"], empty)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("No skein index found", proc.stderr)
            proc2 = run_cli(["find", "x", "--json"], empty)
            self.assertEqual(proc2.returncode, 2)


if __name__ == "__main__":
    unittest.main()
