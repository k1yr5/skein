"""Indexer tests: walking/ignore rules, incremental re-indexing, and storage schema."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests.helpers import index_files, write_files

from skein.indexer import index_repo
from skein.ignore import (
    cli_excluded,
    discover_files,
    is_gitignored,
    parse_gitignore_line,
)
from skein.queries import Graph
from skein.storage import load_graph, read_stats
from skein.watch import watch_repo


class IgnoreAndDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write_files(
            self.root,
            {
                ".gitignore": "ignored.py\ncache/\n*.gen.py\n!keep.gen.py\n",
                "keep.py": "def keep():\n    pass\n",
                "ignored.py": "def ignored():\n    pass\n",
                "cache/x.py": "def cached():\n    pass\n",
                "foo.gen.py": "def generated():\n    pass\n",
                "keep.gen.py": "def kept():\n    pass\n",
                "vendor/v.py": "def vendor():\n    pass\n",
                "notes.tmp.py": "def temp():\n    pass\n",
                "docs/README.md": "# Docs\n",
                "sub/.gitignore": "secret.py\n!keep_me.py\n",
                "sub/secret.py": "def secret():\n    pass\n",
                "sub/keep_me.py": "def keep_me():\n    pass\n",
                "sub/ok.py": "def ok():\n    pass\n",
                "node_modules/pkg/index.js": "export function ignored() {}\n",
            },
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_gitignore_basics_nested_rules_and_cli_exclude(self):
        found = discover_files(self.root, exclude=["vendor", "*.tmp.py"])
        self.assertEqual(
            found,
            ["docs/README.md", "keep.gen.py", "keep.py", "sub/keep_me.py", "sub/ok.py"],
        )
        self.assertTrue(cli_excluded("vendor/v.py", ["vendor"]))
        self.assertTrue(cli_excluded("nested/dir/file.tmp.py", ["*.tmp.py"]))
        self.assertFalse(cli_excluded("keep.py", ["vendor", "*.gen.py"]))

    def test_negation_inside_wildcard_directory_rule(self):
        write_files(
            self.root,
            {
                ".gitignore": "build/*\n!build/keep.py\n",
                "build/drop.py": "def drop():\n    pass\n",
                "build/keep.py": "def keep():\n    pass\n",
            },
        )
        found = discover_files(self.root, exclude=["vendor", "*.tmp.py"])
        self.assertIn("build/keep.py", found)
        self.assertNotIn("build/drop.py", found)

    def test_gitignore_escapes_and_character_classes(self):
        def rules(pattern):
            return [parse_gitignore_line(pattern, "")]

        # Backslash-quoted metacharacters and spaces match literally.
        self.assertTrue(is_gitignored("*", rules(r"\*")))
        self.assertFalse(is_gitignored("abc", rules(r"\*")))
        self.assertTrue(is_gitignored("a?b", rules(r"a\?b")))
        self.assertFalse(is_gitignored("axb", rules(r"a\?b")))
        self.assertTrue(is_gitignored("[abc]", rules(r"\[abc\]")))
        self.assertTrue(is_gitignored("foo#bar", rules(r"foo\#bar")))
        self.assertTrue(is_gitignored("foo ", rules(r"foo\ ")))
        self.assertFalse(is_gitignored("foo", rules(r"foo\ ")))
        # A leading "#" only starts a comment in column 0.
        self.assertIsNone(parse_gitignore_line("# comment", ""))
        self.assertTrue(is_gitignored(" #note", rules(" #note")))

        # "]" directly after "[" or "[!" is a literal class member.
        self.assertTrue(is_gitignored("b", rules("[!]a]")))
        self.assertFalse(is_gitignored("a", rules("[!]a]")))
        self.assertFalse(is_gitignored("]", rules("[!]a]")))
        self.assertTrue(is_gitignored("]", rules("[]a]")))
        self.assertTrue(is_gitignored("-", rules("[a\\-c]")))
        # An unterminated class aborts the match like git's wildmatch.
        self.assertFalse(is_gitignored("[abc", rules("[abc")))

        # "**" only crosses directories as a whole path segment.
        self.assertTrue(is_gitignored("b", rules("**/b")))
        self.assertTrue(is_gitignored("a/x/y", rules("a/**")))
        self.assertTrue(is_gitignored("a/b", rules("a/**/b")))
        self.assertTrue(is_gitignored("a/x/y/b", rules("a/**/b")))
        self.assertTrue(is_gitignored("a/xb", rules("a/**b")))
        self.assertFalse(is_gitignored("a/x/b", rules("a/**b")))
        self.assertTrue(is_gitignored("a/xxb", rules("a/***b")))
        self.assertFalse(is_gitignored("a/x/yb", rules("a/***b")))

    def test_gitignore_character_classes_follow_git_wildmatch(self):
        def rules(pattern):
            return [parse_gitignore_line(pattern, "")]

        # A leading "!" or "^" negates the class, as in git's wildmatch.
        self.assertTrue(is_gitignored("b.py", rules("[^a].py")))
        self.assertTrue(is_gitignored("^.py", rules("[^a].py")))
        self.assertFalse(is_gitignored("a.py", rules("[^a].py")))
        self.assertTrue(is_gitignored("d.py", rules("[^a-c].py")))
        self.assertFalse(is_gitignored("b.py", rules("[^a-c].py")))
        self.assertFalse(is_gitignored("^.py", rules("[^^].py")))
        self.assertTrue(is_gitignored("a.py", rules("[^^].py")))

        # POSIX classes expand to their ASCII sets, alone or next to ranges.
        self.assertTrue(is_gitignored("7.py", rules("[[:digit:]].py")))
        self.assertFalse(is_gitignored("a.py", rules("[[:digit:]].py")))
        self.assertTrue(is_gitignored("F.py", rules("[[:xdigit:]].py")))
        self.assertFalse(is_gitignored("g.py", rules("[[:xdigit:]].py")))
        self.assertTrue(is_gitignored("_.py", rules("[[:punct:]].py")))
        self.assertFalse(is_gitignored("a.py", rules("[[:punct:]].py")))
        self.assertTrue(is_gitignored("!.py", rules("[![:digit:]].py")))
        self.assertFalse(is_gitignored("5.py", rules("[![:digit:]].py")))
        self.assertTrue(is_gitignored("b.py", rules("[[:digit:]a-c].py")))
        self.assertFalse(is_gitignored("d.py", rules("[[:digit:]a-c].py")))

        # An unknown POSIX class aborts the pattern like git's wildmatch.
        self.assertFalse(is_gitignored("a.py", rules("[[:foo:]].py")))
        self.assertFalse(is_gitignored("1.py", rules("[[:foo:]].py")))

        # A reversed range keeps its start character and never raises.
        self.assertTrue(is_gitignored("z.py", rules("[z-a].py")))
        self.assertFalse(is_gitignored("a.py", rules("[z-a].py")))
        self.assertFalse(is_gitignored("-.py", rules("[z-a].py")))
        self.assertTrue(is_gitignored("a.py", rules("[a-c-e].py")))
        self.assertTrue(is_gitignored("-.py", rules("[a-c-e].py")))

    def test_escaped_brackets_in_gitignore_do_not_break_walker(self):
        write_files(
            self.root,
            {
                ".gitignore": "\\[draft\\].py\n[ab]x.py\n",
                "[draft].py": "def draft():\n    pass\n",
                "draft.py": "def real():\n    pass\n",
                "ax.py": "def ax():\n    pass\n",
                "cx.py": "def cx():\n    pass\n",
                "keep.py": "def keep():\n    pass\n",
            },
        )
        found = discover_files(self.root, exclude=["vendor", "*.tmp.py"])
        self.assertIn("draft.py", found)
        self.assertIn("cx.py", found)
        self.assertIn("keep.py", found)
        self.assertNotIn("[draft].py", found)
        self.assertNotIn("ax.py", found)

    def test_builtin_dirs_are_skipped(self):
        write_files(
            self.root,
            {
                ".git/hooks/x.py": "def hook(): pass\n",
                ".skein/foo.py": "def internal(): pass\n",
                "__pycache__/x.py": "def bytecode(): pass\n",
            },
        )
        found = discover_files(self.root, exclude=["vendor", "*.tmp.py"])
        self.assertFalse(any(path.startswith((".git/", ".skein/", "__pycache__/", "node_modules/")) for path in found))

    def test_index_repo_respects_excludes_and_creates_db(self):
        result = index_repo(self.root, exclude=["vendor", "*.tmp.py"])
        self.assertEqual(result["files_scanned"], 5)
        self.assertEqual(result["files_indexed"], 5)
        self.assertEqual(result["files_skipped"], 0)
        self.assertEqual(result["added"], ["docs/README.md", "keep.gen.py", "keep.py", "sub/keep_me.py", "sub/ok.py"])
        self.assertTrue(Path(result["db"]).is_file())
        self.assertFalse(result["reused_index"])
        self.assertEqual(result["errors"], [])


class IncrementalIndexerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write_files(
            self.root,
            {
                "pkg/__init__.py": "",
                "pkg/lib.py": "def target():\n    return 1\n",
                "pkg/app.py": "from .lib import target\n\ndef run():\n    return target()\n",
                "README.md": "# Demo\n\n[docs](pkg/app.py)\n",
            },
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_first_index_then_skip_unchanged(self):
        first = index_repo(self.root)
        self.assertFalse(first["reused_index"])
        self.assertEqual(first["files_scanned"], 4)
        self.assertEqual(first["files_indexed"], 4)
        self.assertEqual(first["files_skipped"], 0)
        self.assertEqual(first["files_added"], 4)
        self.assertEqual(first["files_removed"], 0)
        self.assertGreater(first["nodes"], 0)
        self.assertGreater(first["edges"], 0)

        second = index_repo(self.root)
        self.assertTrue(second["reused_index"])
        self.assertEqual(second["files_scanned"], 4)
        self.assertEqual(second["files_indexed"], 0)
        self.assertEqual(second["files_skipped"], 4)
        self.assertEqual(second["added"], [])
        self.assertEqual(second["updated"], [])
        self.assertEqual(second["removed"], [])
        self.assertEqual(second["nodes"], first["nodes"])
        self.assertEqual(second["edges"], first["edges"])

    def test_modify_reparse_only_changed_and_remove_purges(self):
        first = index_repo(self.root)
        db = Path(first["db"])

        # Modify one file; unchanged files must be skipped.
        (self.root / "pkg" / "lib.py").write_text(
            "def target():\n    return 2\n\ndef extra():\n    return target()\n", encoding="utf-8"
        )
        changed = index_repo(self.root)
        self.assertFalse(changed["reused_index"])
        self.assertEqual(changed["files_indexed"], 1)
        self.assertEqual(changed["files_skipped"], 3)
        self.assertEqual(changed["updated"], ["pkg/lib.py"])
        self.assertEqual(changed["removed"], [])
        graph = Graph(db)
        callers = graph.callers("target")["callers"]
        self.assertEqual(
            sorted((item["node"]["qualified_name"], item["edge"]["resolution"]) for item in callers),
            [("pkg.app.run", "exact"), ("pkg.lib.extra", "exact")],
        )

        # Add a new file.
        (self.root / "pkg" / "more.py").write_text("def more():\n    return 3\n", encoding="utf-8")
        added = index_repo(self.root)
        self.assertEqual(added["files_indexed"], 1)
        self.assertEqual(added["files_skipped"], 4)
        self.assertEqual(added["added"], ["pkg/more.py"])
        self.assertIn("pkg.more.more", {node["qualified_name"] for node in Graph(db).nodes})

        # Delete the callee: app.run's call must become an unresolved edge and the callee purged.
        (self.root / "pkg" / "lib.py").unlink()
        removed = index_repo(self.root)
        self.assertEqual(removed["files_indexed"], 0)
        self.assertEqual(removed["files_skipped"], 4)
        self.assertEqual(removed["removed"], ["pkg/lib.py"])
        self.assertGreaterEqual(removed["files_removed"], 1)
        graph = Graph(db)
        names = {node["qualified_name"] for node in graph.nodes}
        self.assertNotIn("pkg.lib.target", names)
        self.assertNotIn("pkg.lib.extra", names)
        self.assertEqual(graph.callees("pkg.app.run")["count"], 0)
        data = load_graph(db)
        unresolved = [
            edge
            for edge in data["edges"]
            if edge["kind"] == "calls" and edge["dst"] is None and edge["file"] == "pkg/app.py"
        ]
        self.assertEqual([(edge["target"], edge["resolution"], edge["line"]) for edge in unresolved], [("target", "unresolved", 4)])
        self.assertNotIn("pkg/lib.py", {row["path"] for row in data["files"]})

    def test_force_reindexes_everything_and_ids_stay_stable(self):
        first = index_repo(self.root)
        db = Path(first["db"])
        before = load_graph(db)
        db.unlink()
        forced = index_repo(self.root, force=True)
        after = load_graph(db)
        self.assertEqual(forced["files_indexed"], 4)
        self.assertEqual(forced["files_skipped"], 0)
        self.assertEqual([(n["id"], n["kind"], n["qualified_name"]) for n in before["nodes"]], [(n["id"], n["kind"], n["qualified_name"]) for n in after["nodes"]])
        self.assertEqual(
            [(e["src"], e.get("dst"), e["kind"], e["file"], e["line"], e["resolution"], e.get("target")) for e in before["edges"]],
            [(e["src"], e.get("dst"), e["kind"], e["file"], e["line"], e["resolution"], e.get("target")) for e in after["edges"]],
        )
        forced_two = index_repo(self.root, force=True)
        self.assertEqual(forced_two["files_indexed"], 4)
        self.assertEqual(forced_two["files_skipped"], 0)
        self.assertEqual(
            forced_two["updated"],
            sorted(["README.md", "pkg/__init__.py", "pkg/app.py", "pkg/lib.py"]),
        )

    def test_empty_repository(self):
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        result = index_repo(empty)
        self.assertEqual(result["files_scanned"], 0)
        self.assertEqual(result["nodes"], 0)
        self.assertEqual(result["edges"], 0)
        self.assertTrue(Path(result["db"]).is_file())
        graph = Graph(result["db"])
        self.assertEqual(graph.nodes, [])
        self.assertEqual(graph.find("anything")["count"], 0)
        stats = read_stats(Path(result["db"]))
        self.assertEqual(stats["files"], 0)
        self.assertEqual(stats["nodes"], 0)


class StorageSchemaTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write_files(
            self.root,
            {
                "a.py": "from b import helper\n\ndef run():\n    return helper() + missing()\n",
                "b.py": "def helper():\n    return 1\n",
            },
        )
        self.result = index_repo(self.root)
        self.db = Path(self.result["db"])

    def tearDown(self):
        self._tmp.cleanup()

    def test_tables_indexes_and_meta(self):
        conn = sqlite3.connect(str(self.db))
        try:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"nodes", "edges", "files", "meta"}.issubset(tables))
            indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            for expected in (
                "idx_nodes_name",
                "idx_nodes_qualified_name",
                "idx_nodes_file",
                "idx_nodes_kind",
                "idx_edges_src",
                "idx_edges_dst",
                "idx_edges_kind",
                "idx_edges_file",
            ):
                self.assertIn(expected, indexes)
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            self.assertEqual(meta["schema_version"], "1")
            self.assertIn("last_indexed_at", meta)
            self.assertIn("stats_json", meta)
            files = conn.execute("SELECT path, hash, lang, node_count, edge_count, facts, error FROM files ORDER BY path").fetchall()
            self.assertEqual([row[0] for row in files], ["a.py", "b.py"])
            self.assertTrue(all(len(row[1]) == 64 for row in files))
            self.assertTrue(all(row[5] for row in files))
            facts = json.loads(files[0][5])
            self.assertEqual(facts["path"], "a.py")
            self.assertGreater(files[0][3], 0)
            self.assertGreater(files[0][4], 0)
            self.assertTrue(all(row[6] is None for row in files))
            node_columns = [row[1] for row in conn.execute("PRAGMA table_info(nodes)")]
            self.assertEqual(node_columns, ["id", "kind", "name", "qualified_name", "file", "line_start", "line_end", "lang"])
            edge_columns = [row[1] for row in conn.execute("PRAGMA table_info(edges)")]
            self.assertEqual(edge_columns, ["src", "dst", "kind", "file", "line", "resolution", "target"])
        finally:
            conn.close()

    def test_facts_cache_survives_and_stats_metadata(self):
        stats = read_stats(self.db)
        self.assertEqual(stats["files"], 2)
        self.assertEqual(stats["skein_version"], "0.1.0")
        self.assertEqual(stats["schema_version"], "1")
        self.assertEqual(stats["nodes_by_kind"]["function"], 2)
        self.assertEqual(stats["files_by_lang"], {"python": 2})
        data = load_graph(self.db)
        self.assertEqual(len(data["nodes"]), 6)
        self.assertEqual(data["stats"]["edge_count"], len(data["edges"]))
        meta = data["meta"]
        self.assertEqual(meta["last_indexed_at"], stats["last_indexed_at"])
        self.assertNotIn("facts", data["files"][0])

    def test_parse_error_file_recorded(self):
        write_files(self.root, {"bad.py": "def broken(:\n    pass\n"})
        result = index_repo(self.root)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["path"], "bad.py")
        stats = read_stats(self.db)
        self.assertEqual(stats["files_with_errors"][0]["path"], "bad.py")
        data = load_graph(self.db)
        bad = next(row for row in data["files"] if row["path"] == "bad.py")
        self.assertIn("SyntaxError", bad["error"])


class WatchTests(unittest.TestCase):
    def test_watch_once_emits_line_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_files(root, {"a.py": "def hello():\n    return 1\n"})
            lines = []
            rc = watch_repo(root, once=True, emit=lines.append)
            self.assertEqual(rc, 0)
            self.assertEqual(len(lines), 1)
            self.assertIn("1 files", lines[0])
            self.assertIn("3 nodes", lines[0])

            json_lines = []
            rc = watch_repo(root, once=True, json_output=True, emit=json_lines.append)
            self.assertEqual(rc, 0)
            payload = json.loads(json_lines[0])
            self.assertEqual(payload["files_scanned"], 1)
            self.assertTrue(payload["reused_index"])

    def test_watch_polls_until_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_files(root, {"a.py": "def hello():\n    return 1\n"})
            lines = []
            sleeps = []

            def fake_sleep(seconds):
                sleeps.append(seconds)
                if len(sleeps) >= 2:
                    raise KeyboardInterrupt

            rc = watch_repo(root, interval=0.01, emit=lines.append, sleep=fake_sleep)
            self.assertEqual(rc, 0)
            self.assertEqual(len(lines), 3)
            self.assertEqual(lines[-1], "watch stopped.")
            self.assertEqual(sleeps, [0.01, 0.01])


if __name__ == "__main__":
    unittest.main()
