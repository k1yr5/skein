"""Unit tests for per-language extraction and cross-file resolution."""

from __future__ import annotations

import hashlib
import unittest

from tests.helpers import edges_between, nodes_by_id, nodes_by_qn, resolve_files


class PythonParserTests(unittest.TestCase):
    def setUp(self):
        self.graph = resolve_files(
            {
                "pkg/__init__.py": "",
                "pkg/util.py": (
                    "def traced(fn):\n"
                    "    def wrapper(*args, **kwargs):\n"
                    "        return fn(*args, **kwargs)\n"
                    "    return wrapper\n\n"
                    "def normalize(raw):\n"
                    "    return raw.strip().lower()\n"
                ),
                "pkg/models.py": (
                    "from .util import normalize, traced\n\n"
                    "class Base:\n"
                    "    def label(self):\n"
                    "        return 'base'\n\n"
                    "class Item(Base):\n"
                    "    def __init__(self, name):\n"
                    "        self.name = normalize(name)\n\n"
                    "    @traced\n"
                    "    def describe(self):\n"
                    "        return self.label() + self.name\n"
                ),
                "pkg/app.py": (
                    "from .models import Item\n"
                    "from .util import normalize\n\n"
                    "def build(name):\n"
                    "    item = Item(normalize(name))\n"
                    "    return item.describe()\n\n"
                    "def recurse(n):\n"
                    "    if n <= 0:\n"
                    "        return 0\n"
                    "    return recurse(n - 1)\n"
                ),
                "pkg/broken.py": "def broken(:\n    pass\n",
            }
        )
        self.nodes = nodes_by_qn(self.graph)
        self.by_id = nodes_by_id(self.graph)

    def test_modules_classes_functions_methods_and_nested(self):
        self.assertIn("pkg", self.nodes)
        self.assertIn("pkg.util", self.nodes)
        self.assertIn("pkg.util.traced", self.nodes)
        self.assertIn("pkg.util.traced.wrapper", self.nodes)
        self.assertEqual(self.nodes["pkg.util.traced.wrapper"]["kind"], "function")
        self.assertEqual(self.nodes["pkg.models.Item"]["kind"], "class")
        self.assertEqual(self.nodes["pkg.models.Item.describe"]["kind"], "method")
        self.assertEqual(self.nodes["pkg.models.Item.describe"]["line_start"], 11)
        self.assertEqual(self.nodes["pkg.models.Item.describe"]["line_end"], 13)
        self.assertEqual(self.nodes["pkg.app.build"]["lang"], "python")
        # Nested contains edge and class contains method edge.
        contained = edges_between(self.graph, "pkg.util.traced", "pkg.util.traced.wrapper", "contains")
        self.assertEqual(len(contained), 1)
        self.assertEqual(contained[0]["resolution"], "exact")
        self.assertTrue(edges_between(self.graph, "pkg.models.Item", "pkg.models.Item.describe", "contains"))
        self.assertTrue(edges_between(self.graph, "pkg.models", "pkg.models.Item", "defines"))

    def test_imports_inheritance_decorators_and_calls(self):
        # __init__.py makes pkg importable as a module; relative imports resolve exactly.
        self.assertTrue(edges_between(self.graph, "pkg.models", "pkg.util", "imports"))
        self.assertTrue(edges_between(self.graph, "pkg.app", "pkg.models", "imports"))
        inherit = edges_between(self.graph, "pkg.models.Item", "pkg.models.Base", "inherits")
        self.assertEqual(len(inherit), 1)
        self.assertEqual(inherit[0]["resolution"], "exact")
        refs = edges_between(self.graph, "pkg.models.Item.describe", "pkg.util.traced", "references")
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["line"], 11)
        # Exact via import binding.
        calls = edges_between(self.graph, "pkg.models.Item.__init__", "pkg.util.normalize", "calls")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["resolution"], "exact")
        self.assertEqual(calls[0]["line"], 9)
        # Class instantiation is a call to the class; method via self is exact.
        self.assertTrue(
            edges_between(self.graph, "pkg.app.build", "pkg.models.Item", "calls", None)
        )
        self.assertTrue(
            edges_between(self.graph, "pkg.models.Item.describe", "pkg.models.Base.label", "calls")
        )
        self.assertTrue(
            edges_between(self.graph, "pkg.models.Item.describe", "pkg.util.traced", "references")
        )
        # Recursion resolves to the function itself.
        self.assertTrue(edges_between(self.graph, "pkg.app.recurse", "pkg.app.recurse", "calls"))
        # Receiver type is unknown: method matches by unique name.
        calls = edges_between(self.graph, "pkg.app.build", "pkg.models.Item.describe", "calls")
        self.assertEqual(calls[0]["resolution"], "name_match")
        # Builtin / attribute on unknown type stays unresolved but is not hidden.
        unresolved = [
            edge
            for edge in self.graph["edges"]
            if edge["dst"] is None and edge["resolution"] == "unresolved"
        ]
        self.assertTrue(any(edge.get("target") == "raw.strip" for edge in unresolved))

    def test_syntax_error_file_is_indexed_without_crashing(self):
        self.assertIn("pkg.broken", self.nodes)
        self.assertNotIn("pkg.broken.broken", self.nodes)
        broken_edges = edges_between(self.graph, "pkg.broken", None, "calls")
        self.assertEqual(broken_edges, [])

    def test_syntax_error_fact_has_file_module_and_error(self):
        from skein.parsers import parse_python

        fact = parse_python("bad.py", "def broken(:\n    pass\n")
        kinds = {node["kind"] for node in fact["nodes"]}
        self.assertEqual(kinds, {"file", "module"})
        self.assertIn("SyntaxError", fact["error"])
        self.assertEqual(fact["line_count"], 2)

    def test_namespace_package_imports_without_init(self):
        graph = resolve_files(
            {
                "pkg/a.py": (
                    "from . import b\n"
                    "from .b import helper as h\n"
                    "import pkg.b\n\n"
                    "def run():\n"
                    "    b.helper()\n"
                    "    h()\n"
                    "    pkg.b.helper()\n"
                ),
                "pkg/b.py": "def helper():\n    return 1\n",
            }
        )
        calls = edges_between(graph, "pkg.a.run", "pkg.b.helper", "calls")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(edge["resolution"] == "exact" for edge in calls))
        imports = edges_between(graph, "pkg.a", "pkg.b", "imports")
        self.assertEqual(len(imports), 3)
        self.assertFalse(any(edge.get("target") == "pkg" for edge in graph["edges"] if edge["kind"] == "imports"))


class JsTsParserTests(unittest.TestCase):
    def setUp(self):
        self.graph = resolve_files(
            {
                "src/util.ts": (
                    "export function format(name: string): string {\n"
                    "  // fakeCall() inside a comment must be ignored\n"
                    "  const msg = 'notACall()';\n"
                    "  return `${msg}:${name.trim()}`;\n"
                    "}\n\n"
                    "export default function identity(value: string): string {\n"
                    "  return value;\n"
                    "}\n"
                ),
                "src/base.ts": (
                    "export class Base {\n"
                    "  greet(): string { return 'hi'; }\n"
                    "}\n"
                ),
                "src/app.tsx": (
                    "import identity, { format as fmt } from './util';\n"
                    "import * as util from './util';\n"
                    "import { Base } from './base';\n"
                    "const Legacy = require('./legacy');\n"
                    "const { helper: h } = require('./legacy');\n\n"
                    "export class Greeter extends Base {\n"
                    "  constructor(private prefix: string) { super(); }\n"
                    "  async run(name: string): Promise<string> {\n"
                    "    const inner = `value ${fmt(name)} and ${util.format(name)}`;\n"
                    "    return identity(inner) + h(name) + Legacy.extra() + missingCall();\n"
                    "  }\n"
                    "}\n\n"
                    "export const arrow = (x: string): string => identity(x);\n"
                    "export const mul = (a: number, b: number) => {\n"
                    "  return a * b;\n"
                    "};\n"
                ),
                "src/legacy.js": (
                    "function helper(v) { return v; }\n"
                    "function extra() { return helper(1); }\n"
                    "module.exports = { helper, extra };\n"
                ),
            }
        )
        self.nodes = nodes_by_qn(self.graph)
        self.by_id = nodes_by_id(self.graph)

    def test_exports_classes_methods_arrows_and_js(self):
        self.assertIn("src/util.format", self.nodes)
        self.assertIn("src/util.identity", self.nodes)
        self.assertEqual(self.nodes["src/util.identity"]["kind"], "function")
        self.assertIn("src/app.Greeter", self.nodes)
        self.assertEqual(self.nodes["src/app.Greeter"]["kind"], "class")
        self.assertIn("src/app.Greeter.constructor", self.nodes)
        self.assertEqual(self.nodes["src/app.Greeter.constructor"]["kind"], "method")
        self.assertIn("src/app.Greeter.run", self.nodes)
        self.assertEqual(self.nodes["src/app.Greeter.run"]["line_start"], 9)
        self.assertEqual(self.nodes["src/app.Greeter.run"]["line_end"], 12)
        self.assertIn("src/app.arrow", self.nodes)
        self.assertIn("src/app.mul", self.nodes)
        self.assertEqual(self.nodes["src/app.mul"]["line_end"], 18)
        # legacy.js is indexed as JavaScript.
        self.assertIn("src/legacy.helper", self.nodes)
        self.assertEqual(self.nodes["src/legacy.extra"]["lang"], "javascript")

    def test_imports_requires_and_calls(self):
        self.assertTrue(edges_between(self.graph, "src/app", "src/util", "imports"))
        self.assertTrue(edges_between(self.graph, "src/app", "src/base", "imports"))
        self.assertTrue(edges_between(self.graph, "src/app", "src/legacy", "imports"))
        # require destructuring resolves helper exactly; namespace require resolves extra.
        self.assertTrue(edges_between(self.graph, "src/app.Greeter.run", "src/legacy.helper", "calls"))
        self.assertTrue(edges_between(self.graph, "src/app.Greeter.run", "src/legacy.extra", "calls"))
        # Imported default + named + namespace member calls all resolve exactly.
        for target in ("src/util.identity", "src/util.format"):
            calls = edges_between(self.graph, "src/app.Greeter.run", target, "calls")
            self.assertEqual(len(calls), 1, target)
            self.assertEqual(calls[0]["resolution"], "exact")
        self.assertTrue(edges_between(self.graph, "src/app.arrow", "src/util.identity", "calls"))
        # Inherits through named import is exact.
        inherit = edges_between(self.graph, "src/app.Greeter", "src/base.Base", "inherits")
        self.assertEqual(len(inherit), 1)
        self.assertEqual(inherit[0]["resolution"], "exact")
        # `name.trim` is an unknown-receiver call, not a comment or string false positive.
        calls = edges_between(self.graph, "src/util.format", None, "calls")
        targets = sorted(edge.get("target") for edge in calls if edge["dst"] is None)
        self.assertIn("name.trim", targets)
        self.assertNotIn("fakeCall", targets)
        self.assertNotIn("notACall", targets)
        # Legacy extra calls helper in its own module body/function.
        self.assertTrue(edges_between(self.graph, "src/legacy.extra", "src/legacy.helper", "calls"))

    def test_template_interpolation_calls_are_scanned_and_missing_calls_unresolved(self):
        calls = edges_between(self.graph, "src/app.Greeter.run", None, "calls")
        unresolved = sorted(edge.get("target") for edge in calls if edge["dst"] is None)
        self.assertIn("missingCall", unresolved)
        resolved = {
            self.by_id[edge["dst"]]["qualified_name"] for edge in calls if edge["dst"] is not None
        }
        self.assertEqual(
            resolved,
            {"src/util.format", "src/util.identity", "src/legacy.helper", "src/legacy.extra"},
        )

    def test_require_import_line_numbers(self):
        imports = [e for e in self.graph["edges"] if e["kind"] == "imports" and e["file"] == "src/app.tsx"]
        lines = sorted(edge["line"] for edge in imports)
        self.assertIn(4, lines)
        self.assertIn(5, lines)
        self.assertIn(1, lines)


class TypeScriptDeclarationCallTests(unittest.TestCase):
    """Body-less TypeScript declarations must never produce phantom `calls` edges."""

    @staticmethod
    def _calls(graph, file_name):
        by_id = nodes_by_id(graph)
        rows = []
        for edge in graph["edges"]:
            if edge["kind"] != "calls" or edge["file"] != file_name:
                continue
            target = by_id[edge["dst"]]["qualified_name"] if edge.get("dst") else edge.get("target")
            rows.append((by_id[edge["src"]]["qualified_name"], target, edge["line"], edge["resolution"]))
        return sorted(rows, key=lambda row: (row[2], row[0], row[1] or ""))

    def test_interface_method_signatures_are_not_calls(self):
        graph = resolve_files(
            {
                "src/speaker.ts": (
                    "export interface Speaker {\n"
                    "  speak(name: string): string;\n"
                    "  onClick: () => void;\n"
                    "  nested: { ping(): void };\n"
                    "}\n"
                ),
                "src/log.ts": (
                    "export function speak(n: string): string {\n"
                    "  return n;\n"
                    "}\n"
                    "export function ping(): void {}\n"
                ),
            }
        )
        self.assertEqual(self._calls(graph, "src/speaker.ts"), [])
        nodes = nodes_by_qn(graph)
        self.assertEqual(nodes["src/speaker.Speaker"]["kind"], "trait")
        self.assertEqual((nodes["src/speaker.Speaker"]["line_start"], nodes["src/speaker.Speaker"]["line_end"]), (1, 5))
        self.assertIn("src/log.speak", nodes)
        self.assertIn("src/log.ping", nodes)

    def test_type_literals_and_type_aliases_are_not_calls(self):
        graph = resolve_files(
            {
                "src/types.ts": (
                    "export type Handler = {\n"
                    "  handle(v: string): void;\n"
                    "  nested: { ping(): void };\n"
                    "};\n\n"
                    "export type Click = { onClick: () => void };\n"
                    "export type Fn = (x: string) => { run(): void };\n"
                ),
                "src/impl.ts": (
                    "export function handle(v: string): void {}\n"
                    "export function ping(): void {}\n"
                    "export function run(): void {}\n"
                ),
            }
        )
        self.assertEqual(self._calls(graph, "src/types.ts"), [])
        self.assertIn("src/impl.handle", nodes_by_qn(graph))

    def test_overload_signatures_only_implementation_body_counts(self):
        graph = resolve_files(
            {
                "src/a.ts": (
                    "export function pick(x: string): string;\n"
                    "export function pick(x: number): number;\n"
                    "export function pick(x: any): any {\n"
                    "  return helper(x);\n"
                    "}\n\n"
                    "function helper(v: any) { return v; }\n\n"
                    "pick(\"x\");\n"
                ),
            }
        )
        calls = self._calls(graph, "src/a.ts")
        self.assertEqual(
            calls,
            [
                ("src/a.pick", "src/a.helper", 4, "exact"),
                ("src/a", "src/a.pick", 9, "exact"),
            ],
        )
        # Overload signatures are not emitted as duplicate function nodes; the
        # implementation owns the node and the line span.
        pick_nodes = [
            node for node in graph["nodes"] if node["kind"] == "function" and node["qualified_name"] == "src/a.pick"
        ]
        self.assertEqual(len(pick_nodes), 1)
        self.assertEqual((pick_nodes[0]["line_start"], pick_nodes[0]["line_end"]), (3, 5))

    def test_semicolonless_overloads_and_return_type_literals(self):
        graph = resolve_files(
            {
                "src/a.ts": (
                    "export function pick(x: string): string\n"
                    "export function pick(x: number): number\n"
                    "export function pick(x: any): any {\n"
                    "  return helper(x);\n"
                    "}\n"
                    "function helper(v: any) { return v }\n"
                    "export function make(cb: { onClick: () => void }): { run(): void } {\n"
                    "  cb();\n"
                    "  return { run: () => helper(1) };\n"
                    "}\n"
                ),
            }
        )
        self.assertEqual(
            self._calls(graph, "src/a.ts"),
            [
                ("src/a.pick", "src/a.helper", 4, "exact"),
                ("src/a.make", "cb", 8, "unresolved"),
                ("src/a.make", "src/a.helper", 9, "exact"),
            ],
        )

    def test_declare_ambient_and_definition_files_emit_no_calls(self):
        graph = resolve_files(
            {
                "src/ambient.ts": (
                    "export declare function ghost(x: number): string;\n"
                    "declare function ghost2(x: { run(): void }): { ping(): void };\n"
                    "declare const ambient: { handle(v: string): void };\n"
                    "declare class AmbientService {\n"
                    "  compute(): { run(): void };\n"
                    "}\n"
                    "export declare class AmbientBox {\n"
                    "  toggle(cb: { onClick: () => void }): void;\n"
                    "}\n"
                ),
                "src/types.d.ts": (
                    "export declare function ghost(x: number): string;\n"
                    "export function ambientFn(x: { run(): void }): void;\n"
                ),
                "src/impl.ts": (
                    "export function ghost(x: number): string { return String(x); }\n"
                    "export function run(): void {}\n"
                    "export function ping(): void {}\n"
                    "export function handle(v: string): void {}\n"
                ),
            }
        )
        self.assertEqual(self._calls(graph, "src/ambient.ts"), [])
        self.assertEqual(self._calls(graph, "src/types.d.ts"), [])

    def test_real_calls_inside_functions_with_type_literals_still_count(self):
        graph = resolve_files(
            {
                "src/withtypes.ts": (
                    "export type Handler = { handle(v: string): void };\n"
                    "export function make(cb: { onClick: () => void }): { run(): void } {\n"
                    "  helper();\n"
                    "  cb();\n"
                    "  return { run: () => helper(1) };\n"
                    "}\n"
                    "function helper() { return 1; }\n"
                ),
            }
        )
        calls = self._calls(graph, "src/withtypes.ts")
        self.assertEqual(
            calls,
            [
                ("src/withtypes.make", "src/withtypes.helper", 3, "exact"),
                ("src/withtypes.make", "cb", 4, "unresolved"),
                ("src/withtypes.make", "src/withtypes.helper", 5, "exact"),
            ],
        )


class GoParserTests(unittest.TestCase):
    def setUp(self):
        self.graph = resolve_files(
            {
                "svc/types.go": (
                    "package svc\n"
                    "import \"fmt\"\n"
                    "type Item struct { N int }\n"
                    "type Store interface { Get(id int) Item }\n"
                ),
                "svc/ops.go": (
                    "package svc\n"
                    "import (\n"
                    "    \"fmt\"\n"
                    "    \"example.com/demo/svc/util\"\n"
                    "    al \"example.com/demo/svc/alias\"\n"
                    ")\n"
                    "func (i Item) Double() int { return i.N * 2 }\n"
                    "func Run() int {\n"
                    "    i := Item{N: 2}\n"
                    "    fmt.Println(len(\"x\"))\n"
                    "    return util.Helper(i.Double()) + al.X() + NewThing()\n"
                    "}\n"
                ),
                "svc/thing.go": "package svc\nfunc NewThing() int { return 7 }\n",
                "svc/util/util.go": "package util\nfunc Helper(n int) int { return n + 1 }\n",
                "svc/alias/a.go": "package alias\nfunc X() int { return 3 }\n",
            }
        )
        self.nodes = nodes_by_qn(self.graph)
        self.by_id = nodes_by_id(self.graph)

    def test_go_nodes_and_methods(self):
        self.assertEqual(self.nodes["svc.types.Item"]["kind"], "struct")
        self.assertEqual(self.nodes["svc.types.Store"]["kind"], "trait")
        self.assertIn("svc.ops.Run", self.nodes)
        self.assertIn("svc.ops.Item.Double", self.nodes)
        self.assertEqual(self.nodes["svc.ops.Item.Double"]["kind"], "method")
        self.assertEqual(self.nodes["svc.ops.Item.Double"]["line_start"], 7)
        # Cross-file receiver type contains edge.
        self.assertTrue(edges_between(self.graph, "svc.types.Item", "svc.ops.Item.Double", "contains"))

    def test_go_imports_and_calls(self):
        self.assertTrue(edges_between(self.graph, "svc.ops", "svc.util.util", "imports"))
        self.assertTrue(edges_between(self.graph, "svc.ops", "svc.alias.a", "imports"))
        self.assertTrue(
            edges_between(self.graph, "svc.ops", None, "imports", dst_target="fmt")
        )
        calls = edges_between(self.graph, "svc.ops.Run", None, "calls")
        exact_targets = {
            self.by_id[edge["dst"]]["qualified_name"]: edge["resolution"]
            for edge in calls
            if edge["dst"] is not None
        }
        self.assertEqual(exact_targets.get("svc.util.util.Helper"), "exact")
        self.assertEqual(exact_targets.get("svc.alias.a.X"), "exact")
        self.assertEqual(exact_targets.get("svc.thing.NewThing"), "exact")
        self.assertEqual(exact_targets.get("svc.ops.Item.Double"), "name_match")
        self.assertIn("fmt.Println", {edge.get("target") for edge in calls if edge["dst"] is None})
        self.assertIn("len", {edge.get("target") for edge in calls if edge["dst"] is None})
        # Interface signature `Get(` is not a call edge.
        self.assertFalse(any(edge.get("target") == "Get" for edge in self.graph["edges"]))

    def test_go_generic_types_and_methods(self):
        graph = resolve_files(
            {
                "cache/cache.go": (
                    "package cache\n"
                    "type Set[T comparable] struct {\n"
                    "    items map[T]struct{}\n"
                    "}\n"
                    "type Cache[K comparable, V any] interface {\n"
                    "    Get(k K) (V, bool)\n"
                    "}\n"
                    "func (s *Set[T]) Add(v T) {\n"
                    "    s.items[v] = struct{}{}\n"
                    "}\n"
                ),
            }
        )
        nodes = nodes_by_qn(graph)
        self.assertEqual(nodes["cache.cache.Set"]["kind"], "struct")
        self.assertEqual(nodes["cache.cache.Cache"]["kind"], "trait")
        self.assertEqual(nodes["cache.cache.Set.Add"]["kind"], "method")
        self.assertTrue(edges_between(graph, "cache.cache.Set", "cache.cache.Set.Add", "contains"))
        # Generic interface signatures are not call sites.
        self.assertFalse(any(edge.get("target") == "Get" for edge in graph["edges"]))


class RustParserTests(unittest.TestCase):
    def setUp(self):
        self.graph = resolve_files(
            {
                "rust/main.rs": (
                    "mod math;\n"
                    "mod worker;\n"
                    "use crate::math::add;\n"
                    "use crate::worker::{work, helper as h};\n\n"
                    "fn main() {\n"
                    "    let x = add(1, 2);\n"
                    "    let y = h(x);\n"
                    "    work();\n"
                    "    println!(\"{y}\");\n"
                    "}\n"
                ),
                "rust/math.rs": "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n",
                "rust/worker.rs": (
                    "use crate::math::add;\n"
                    "pub trait Runnable { fn run(&self); fn describe(&self) -> String { String::from(\"ok\") } }\n"
                    "pub struct Job { id: i32 }\n"
                    "pub enum State { Ready, Done }\n"
                    "impl Job { pub fn new(id: i32) -> Self { Job { id } } }\n"
                    "impl Runnable for Job { fn run(&self) { work(); } }\n"
                    "pub fn work() -> i32 { add(1, 2) }\n"
                    "pub fn helper(v: i32) -> i32 { work() + v }\n"
                ),
            }
        )
        self.nodes = nodes_by_qn(self.graph)
        self.by_id = nodes_by_id(self.graph)

    def test_rust_declarations(self):
        for qn, kind in (
            ("rust::main", "function"),
            ("rust::math::add", "function"),
            ("rust::worker::Runnable", "trait"),
            ("rust::worker::Job", "struct"),
            ("rust::worker::State", "struct"),  # enum mapped to the struct node kind
            ("rust::worker::Job::new", "method"),
            ("rust::worker::Job::run", "method"),
            ("rust::worker::Runnable::run", "method"),
            ("rust::worker::Runnable::describe", "method"),
            ("rust::worker::work", "function"),
            ("rust::worker::helper", "function"),
        ):
            self.assertIn(qn, self.nodes, qn)
            self.assertEqual(self.nodes[qn]["kind"], kind, qn)

    def test_rust_imports_inheritance_and_calls(self):
        self.assertTrue(edges_between(self.graph, "rust", "rust::math", "imports"))
        self.assertTrue(edges_between(self.graph, "rust", "rust::worker", "imports"))
        self.assertTrue(edges_between(self.graph, "rust::worker", "rust::math", "imports"))
        inherit = edges_between(self.graph, "rust::worker::Job", "rust::worker::Runnable", "inherits")
        self.assertEqual(len(inherit), 1)
        self.assertEqual(inherit[0]["resolution"], "exact")
        exact = {
            self.by_id[edge["dst"]]["qualified_name"]: edge["resolution"]
            for edge in edges_between(self.graph, "rust::main", None, "calls")
            if edge["dst"] is not None
        }
        self.assertEqual(exact.get("rust::math::add"), "exact")
        self.assertEqual(exact.get("rust::worker::helper"), "exact")
        self.assertEqual(exact.get("rust::worker::work"), "exact")
        self.assertTrue(
            edges_between(self.graph, "rust::worker::Job::run", "rust::worker::work", "calls")
        )
        self.assertTrue(
            edges_between(self.graph, "rust::worker::Runnable::describe", None, "calls", dst_target="String::from")
        )
        # Macro `println!` is not a call edge.
        self.assertFalse(any(edge.get("target") == "println" for edge in self.graph["edges"]))

    def test_rust_array_return_types_keep_functions_and_methods(self):
        graph = resolve_files(
            {
                "rust/arrays.rs": (
                    "fn blank() -> [u8; 4] {\n"
                    "    [0; 4]\n"
                    "}\n"
                    "fn parse() -> Result<(), [u8; 4]> {\n"
                    "    Ok(())\n"
                    "}\n"
                    "struct Buf;\n"
                    "impl Buf {\n"
                    "    fn bytes(&self) -> [u8; 32] {\n"
                    "        [0; 32]\n"
                    "    }\n"
                    "}\n"
                    "fn use_them() -> [u8; 4] {\n"
                    "    blank()\n"
                    "}\n"
                ),
            }
        )
        nodes = nodes_by_qn(graph)
        for qn in (
            "rust::arrays::blank",
            "rust::arrays::parse",
            "rust::arrays::Buf::bytes",
            "rust::arrays::use_them",
        ):
            self.assertIn(qn, nodes, qn)
        self.assertEqual(nodes["rust::arrays::Buf::bytes"]["line_end"], 11)
        self.assertTrue(edges_between(graph, "rust::arrays::use_them", "rust::arrays::blank", "calls"))


class CParserTests(unittest.TestCase):
    def setUp(self):
        self.graph = resolve_files(
            {
                "csrc/util.h": "#ifndef UTIL_H\n#define UTIL_H\n#include <stdio.h>\nint add(int a, int b);\n#endif\n",
                "csrc/util.c": (
                    "#include \"util.h\"\n"
                    "#include <stdlib.h>\n"
                    "static int helper(int x) { return x * 2; }\n"
                    "int add(int a, int b) {\n"
                    "    return helper(a) + helper(b);\n"
                    "}\n"
                    "char *dup_str(const char *s) {\n"
                    "    return (char *)s;\n"
                    "}\n"
                ),
                "csrc/main.c": "#include \"util.h\"\nint main(void) {\n    return add(1, 2);\n}\n",
                "csrc/extra.cpp": "int triple(int x) {\n    return x * 3;\n}\n",
            }
        )
        self.nodes = nodes_by_qn(self.graph)
        self.by_id = nodes_by_id(self.graph)

    def test_c_functions_and_headers(self):
        self.assertIn("csrc.util.add", self.nodes)
        self.assertIn("csrc.util.dup_str", self.nodes)
        self.assertIn("csrc.util.helper", self.nodes)
        self.assertIn("csrc.main.main", self.nodes)
        self.assertEqual(self.nodes["csrc.extra.triple"]["lang"], "cpp")
        self.assertEqual(self.nodes["csrc.util.add"]["line_start"], 4)
        self.assertEqual(self.nodes["csrc.util.add"]["line_end"], 6)

    def test_c_includes_and_calls(self):
        self.assertTrue(edges_between(self.graph, "csrc.util", "csrc.util", "imports"))
        self.assertTrue(edges_between(self.graph, "csrc.main", "csrc.util", "imports"))
        self.assertTrue(edges_between(self.graph, "csrc.util", None, "imports", dst_target="stdlib.h"))
        self.assertTrue(edges_between(self.graph, "csrc.util", None, "imports", dst_target="stdio.h"))
        self.assertTrue(edges_between(self.graph, "csrc.util.add", "csrc.util.helper", "calls"))
        calls = edges_between(self.graph, "csrc.main.main", "csrc.util.add", "calls")
        self.assertEqual(calls[0]["resolution"], "name_match")
        # Function prototype in util.h is not a call edge.
        self.assertFalse(any(edge.get("target") == "add" and edge["kind"] == "calls" for edge in self.graph["edges"]))

    def test_cpp_attributes_and_extern_c_blocks(self):
        cpp = (
            "#include <cstdio>\n"  # 1
            "[[nodiscard]] int twice(int x) { return helper(x) * 2; }\n"  # 2
            "[[maybe_unused]]\n"  # 3
            "static int helper(int x)\n"  # 4
            "{\n"  # 5
            "    return x;\n"  # 6
            "}\n"  # 7
            "__attribute__((unused)) static int legacy(int x) { return helper(x); }\n"  # 8
            "__declspec(dllexport) int exported(int x) { return twice(x); }\n"  # 9
            'extern "C" {\n'  # 10
            "int c_entry(int x)\n"  # 11
            "{\n"  # 12
            "    return legacy(x) + exported(x);\n"  # 13
            "}\n"  # 14
            "}\n"  # 15
        )
        graph = resolve_files({"csrc/attrs.cpp": cpp})
        nodes = nodes_by_qn(graph)
        for name in ("twice", "helper", "legacy", "exported", "c_entry"):
            self.assertIn(f"csrc.attrs.{name}", nodes)
        self.assertEqual(nodes["csrc.attrs.twice"]["line_start"], 2)
        self.assertEqual(nodes["csrc.attrs.helper"]["line_end"], 7)
        self.assertEqual(nodes["csrc.attrs.exported"]["line_start"], 9)
        self.assertEqual(nodes["csrc.attrs.c_entry"]["line_start"], 11)
        self.assertEqual(nodes["csrc.attrs.c_entry"]["line_end"], 14)
        # Calls inside attributed and extern "C" bodies are attributed to their functions.
        self.assertTrue(edges_between(graph, "csrc.attrs.twice", "csrc.attrs.helper", "calls"))
        self.assertTrue(edges_between(graph, "csrc.attrs.legacy", "csrc.attrs.helper", "calls"))
        self.assertTrue(edges_between(graph, "csrc.attrs.exported", "csrc.attrs.twice", "calls"))
        self.assertTrue(edges_between(graph, "csrc.attrs.c_entry", "csrc.attrs.legacy", "calls"))
        self.assertTrue(edges_between(graph, "csrc.attrs.c_entry", "csrc.attrs.exported", "calls"))

    def test_cpp_nested_braces_inside_extern_c_stay_unindexed(self):
        cpp = (
            'extern "C" {\n'
            "struct Ops {\n"
            "    int (*run)(int);\n"
            "    int apply(int x) { return x; }\n"
            "};\n"
            "int plain(int x) { return x; }\n"
            "}\n"
        )
        graph = resolve_files({"csrc/ops.cpp": cpp})
        qns = set(nodes_by_qn(graph))
        self.assertIn("csrc.ops.plain", qns)
        self.assertNotIn("csrc.ops.apply", qns)

    def test_cpp_template_and_trailing_return_definitions(self):
        cpp = (
            "template <typename T> T max(T a, T b) {\n"  # 1
            "    return a > b ? a : b;\n"  # 2
            "}\n"  # 3
            "template <typename T>\n"  # 4
            "T min(T a, T b) {\n"  # 5
            "    return a < b ? a : b;\n"  # 6
            "}\n"  # 7
            "auto add(int a, int b) -> int {\n"  # 8
            "    return helper(a, b);\n"  # 9
            "}\n"  # 10
            "template <typename T> std::vector<T> wrap(T v) -> std::vector<T> {\n"  # 11
            "    return helper(v);\n"  # 12
            "}\n"  # 13
        )
        graph = resolve_files({"csrc/modern.cpp": cpp})
        nodes = nodes_by_qn(graph)
        for name in ("max", "min", "add", "wrap"):
            self.assertIn(f"csrc.modern.{name}", nodes, name)
        self.assertEqual(nodes["csrc.modern.max"]["line_start"], 1)
        self.assertEqual(nodes["csrc.modern.min"]["line_start"], 5)
        self.assertEqual(nodes["csrc.modern.add"]["line_start"], 8)
        self.assertEqual(nodes["csrc.modern.wrap"]["line_start"], 11)
        self.assertTrue(edges_between(graph, "csrc.modern.add", None, "calls", dst_target="helper"))
        self.assertTrue(edges_between(graph, "csrc.modern.wrap", None, "calls", dst_target="helper"))

    def test_cpp_digit_separators_keep_later_functions_and_calls(self):
        cpp = (
            "#include <cstdint>\n"  # 1
            "int first() {\n"  # 2
            "    int budget = 1'000'000'000;\n"  # 3
            "    return helper(budget);\n"  # 4
            "}\n"  # 5
            "int second() {\n"  # 6
            "    char q = '\\'';\n"  # 7
            "    int small = 2'500;\n"  # 8
            "    return other(small) + helper(q);\n"  # 9
            "}\n"  # 10
        )
        graph = resolve_files({"csrc/digits.cpp": cpp})
        nodes = nodes_by_qn(graph)
        self.assertIn("csrc.digits.first", nodes)
        self.assertIn("csrc.digits.second", nodes)
        self.assertEqual(nodes["csrc.digits.first"]["line_end"], 5)
        self.assertEqual(nodes["csrc.digits.second"]["line_start"], 6)
        self.assertTrue(edges_between(graph, "csrc.digits.first", None, "calls", dst_target="helper"))
        self.assertTrue(edges_between(graph, "csrc.digits.second", None, "calls", dst_target="other"))
        self.assertTrue(edges_between(graph, "csrc.digits.second", None, "calls", dst_target="helper"))


class DocsAndDeterminismTests(unittest.TestCase):
    def test_docs_nodes_and_references(self):
        graph = resolve_files(
            {
                "README.md": "# Demo Title\n\nSee [config](config.json) and [web](https://example.com).\n",
                "config.json": '{"name": "demo", "schema": {"$ref": "schema.yaml"}}\n',
                "schema.yaml": "root:\n  $ref: config.json\n",
                "notes.md": "# Notes\n\nNo links here.\n",
                "bad.json": "{not valid json",
            }
        )
        nodes = nodes_by_qn(graph)
        self.assertEqual(nodes["README.md"]["name"], "Demo Title")
        self.assertEqual(nodes["config.json"]["kind"], "doc")
        self.assertEqual(nodes["schema.yaml"]["kind"], "doc")
        self.assertTrue(any(n["kind"] == "doc" and n["file"] == "README.md" for n in graph["nodes"]))
        links = [
            edge
            for edge in graph["edges"]
            if edge["kind"] == "references" and edge["dst"] is not None
        ]
        by_id = nodes_by_id(graph)
        refs = {
            (by_id[e["src"]]["file"], by_id[e["dst"]]["file"]): e["resolution"]
            for e in links
        }
        self.assertEqual(refs.get(("README.md", "config.json")), "exact")
        self.assertEqual(refs.get(("config.json", "schema.yaml")), "exact")
        self.assertEqual(refs.get(("schema.yaml", "config.json")), "exact")
        # External links are skipped by the doc scanner.
        self.assertFalse(any("example.com" in (e.get("target") or "") for e in graph["edges"]))

    def test_doc_fact_error_for_invalid_json(self):
        from skein.parsers import parse_doc

        fact = parse_doc("bad.json", "{oops", "json")
        self.assertIn("invalid JSON", fact["error"])
        self.assertEqual({n["kind"] for n in fact["nodes"]}, {"file", "doc"})

    def test_markdown_title_skips_fenced_code_and_keeps_closing_hash(self):
        graph = resolve_files(
            {
                "shell.md": "```bash\n# install deps\nnpm ci\n```\n\n# Real Title\n",
                "tilde.md": "~~~\n# fake heading\n~~~\n\n## C#\n",
                "closing.md": "# Title ###\n",
                "fence-only.md": "```\n# not a heading\n```\n",
            }
        )
        names = {n["file"]: n["name"] for n in graph["nodes"] if n["kind"] == "doc"}
        self.assertEqual(names["shell.md"], "Real Title")
        self.assertEqual(names["tilde.md"], "C#")
        self.assertEqual(names["closing.md"], "Title")
        self.assertEqual(names["fence-only.md"], "fence-only.md")

    def test_stable_ids_deterministic_order_and_resolution_values(self):
        files = {
            "a.py": "from b import helper\n\ndef run():\n    return helper() + len([])\n",
            "b.py": "def helper():\n    return 1\n",
        }
        first = resolve_files(files)
        second = resolve_files(dict(reversed(list(files.items()))))
        self.assertEqual(first, second)
        # Same nodes and edges from reversed input order.
        self.assertEqual([n["id"] for n in first["nodes"]], [n["id"] for n in second["nodes"]])
        self.assertEqual(first["edges"], second["edges"])
        for node in first["nodes"]:
            raw = f"{node['file']}\x00{node['kind']}\x00{node['qualified_name']}".encode("utf-8")
            self.assertEqual(node["id"], "n_" + hashlib.sha1(raw).hexdigest()[:16])
            self.assertEqual(
                list(node.keys()),
                ["id", "kind", "name", "qualified_name", "file", "line_start", "line_end", "lang"],
            )
        for edge in first["edges"]:
            self.assertIn(edge["resolution"], ("exact", "name_match", "unresolved"))
            self.assertIn(edge["kind"], ("contains", "defines", "imports", "calls", "inherits", "references"))
            if edge["dst"] is None:
                self.assertEqual(edge["resolution"], "unresolved")
                self.assertIn("target", edge)
            else:
                self.assertIn(edge["dst"], nodes_by_id(first))
        # Same QN/kind/path always hashes to the same id.
        third = resolve_files({"a.py": files["a.py"], "b.py": "def helper():\n    return 2\n"})
        self.assertEqual(
            nodes_by_qn(first)["a.run"]["id"], nodes_by_qn(third)["a.run"]["id"]
        )


class JavaScriptThisAndSuperCallTests(unittest.TestCase):
    """`this.method()` / `super.method()` calls resolve through the enclosing class."""

    def setUp(self):
        self.graph = resolve_files(
            {
                "src/service.ts": (
                    "export class Base {\n"
                    "  start(): void {}\n"
                    "}\n\n"
                    "export class Service extends Base {\n"
                    "  run(): void {\n"
                    "    this.prepare();\n"
                    "    super.start();\n"
                    "    this.cache.get('key');\n"
                    "  }\n\n"
                    "  prepare(): void {}\n"
                    "}\n"
                ),
            }
        )

    def test_this_and_super_calls_are_recorded(self):
        calls = edges_between(self.graph, "src/service.Service.run", None, "calls")
        by_id = nodes_by_id(self.graph)
        resolved = {
            by_id[edge["dst"]]["qualified_name"]: edge["resolution"]
            for edge in calls
            if edge.get("dst") is not None
        }
        self.assertEqual(resolved.get("src/service.Service.prepare"), "exact")
        self.assertIn("src/service.Base.start", resolved)
        # Field chains through `this` are not direct method calls on the class.
        self.assertEqual(
            sorted(edge.get("target") or "" for edge in calls if edge.get("dst") is None),
            [],
        )


if __name__ == "__main__":
    unittest.main()
