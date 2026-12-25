"""Resolve per-file facts into one deterministic, explained graph.

Resolution policy, in order of preference:

* ``exact``      - import bindings, lexical scope, module/package qualification,
                   explicit class/self/base relationships
* ``name_match``  - a receiver type was unknown, or a name is globally unique
* ``unresolved``  - external/builtin/ambiguous; the edge is kept with ``dst: null``
                   and a ``target`` label so the graph never hides a guess
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .model import (
    EDGE_KINDS,
    KINDS,
    RESOLUTIONS,
    SYMBOL_KINDS,
    dedupe_edges,
    make_edge,
    node_sort_key,
)

EXPR_SPLIT_RE = re.compile(r"::|\.|->")


def _common_dir_depth(path_a: str, path_b: str) -> int:
    dirs_a = path_a.split("/")[:-1]
    dirs_b = path_b.split("/")[:-1]
    count = 0
    for left, right in zip(dirs_a, dirs_b):
        if left != right:
            break
        count += 1
    return count


def _is_under(path: str, directory: str) -> bool:
    if directory == "":
        return True
    return path == directory or path.startswith(directory + "/")


class GraphResolver:
    def __init__(self, facts: List[Dict[str, Any]]):
        self.facts = sorted(facts, key=lambda item: item["path"])
        self.facts_by_path: Dict[str, Dict[str, Any]] = {
            fact["path"]: fact for fact in self.facts
        }
        self.known_paths = set(self.facts_by_path)
        self.nodes_by_id: Dict[str, Dict[str, Any]] = {}
        self.nodes_by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for fact in self.facts:
            for node in fact.get("nodes", []):
                if node["id"] in self.nodes_by_id:
                    continue
                self.nodes_by_id[node["id"]] = node
                self.nodes_by_file[node["file"]].append(node)

        self.file_nodes: Dict[str, Dict[str, Any]] = {}
        self.module_by_file: Dict[str, Dict[str, Any]] = {}
        self.modules_by_qn: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.symbols_by_name: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.symbols_by_qn: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.symbols_by_file_qn: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.methods_by_name: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for node in self.nodes_by_id.values():
            kind = node["kind"]
            if kind == "file":
                self.file_nodes[node["file"]] = node
            elif kind == "module":
                self.module_by_file[node["file"]] = node
                self.modules_by_qn[node["qualified_name"]].append(node)
            elif kind in SYMBOL_KINDS:
                self.symbols_by_name[node["name"]].append(node)
                self.symbols_by_qn[node["qualified_name"]].append(node)
                self.symbols_by_file_qn.setdefault((node["file"], node["qualified_name"]), node)
                if kind == "method":
                    self.methods_by_name[node["name"]].append(node)

        for values in (
            self.modules_by_qn,
            self.symbols_by_name,
            self.symbols_by_qn,
            self.methods_by_name,
        ):
            for key in values:
                values[key].sort(key=node_sort_key)

        self.edges: List[Dict[str, Any]] = []
        self.edge_keys = set()

    # ------------------------------------------------------------------ edge helpers
    def add_edge(
        self,
        src: str,
        dst: Optional[str],
        kind: str,
        file: str,
        line: int,
        resolution: str,
        target: Optional[str] = None,
    ) -> None:
        if dst is not None:
            if dst not in self.nodes_by_id or src not in self.nodes_by_id:
                dst = None
                resolution = "unresolved"
                target = target or "?"
            elif resolution == "unresolved":
                resolution = "name_match"
        if dst is None:
            resolution = "unresolved"
            target = target or "?"
        edge = make_edge(src, dst, kind, file, line, resolution, target if dst is None else None)
        key = (
            edge["src"],
            edge.get("dst"),
            edge["kind"],
            edge["file"],
            edge["line"],
            edge["resolution"],
            edge.get("target"),
        )
        if key in self.edge_keys:
            return
        self.edge_keys.add(key)
        self.edges.append(edge)

    # ------------------------------------------------------------------ lookups
    def find_module(
        self,
        qn: str,
        *,
        lang: Optional[str] = None,
        prefer_path: Optional[str] = None,
        crate_dir: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        candidates = list(self.modules_by_qn.get(qn, []))
        if lang:
            candidates = [node for node in candidates if node["lang"] == lang]
        if crate_dir is not None:
            in_crate = [node for node in candidates if _is_under(node["file"], crate_dir)]
            if in_crate:
                candidates = in_crate
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        if prefer_path:
            candidates.sort(
                key=lambda node: (
                    -_common_dir_depth(prefer_path, node["file"]),
                    node["file"],
                )
            )
        return candidates[0]

    def find_symbol_in_module(self, module_node: Dict[str, Any], suffix: str) -> Optional[Dict[str, Any]]:
        file = module_node["file"]
        mod_qn = module_node["qualified_name"]
        candidates = [f"{mod_qn}.{suffix}"]
        rust_suffix = suffix.replace(".", "::")
        rust_candidate = f"{mod_qn}::{rust_suffix}" if mod_qn else f"crate::{rust_suffix}"
        if rust_candidate != candidates[0]:
            candidates.append(rust_candidate)
        for qn in candidates:
            found = self.symbols_by_file_qn.get((file, qn))
            if found:
                return found
        # Fallback: a uniquely named symbol living in that module file.
        matches = [
            node
            for node in self.nodes_by_file.get(file, [])
            if node["kind"] in SYMBOL_KINDS and node["name"] == suffix.split(".")[-1]
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    def unique_symbol(
        self,
        name: str,
        kinds: Optional[Iterable[str]] = None,
        lang: Optional[str] = None,
        langs: Optional[Iterable[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        candidates = self.symbols_by_name.get(name, [])
        if kinds is not None:
            allowed = set(kinds)
            candidates = [node for node in candidates if node["kind"] in allowed]
        if lang is not None:
            candidates = [node for node in candidates if node["lang"] == lang]
        if langs is not None:
            allowed_langs = set(langs)
            candidates = [node for node in candidates if node["lang"] in allowed_langs]
        if len(candidates) == 1:
            return candidates[0]
        return None

    def find_symbol_by_qn(
        self,
        qn: str,
        *,
        lang: Optional[str] = None,
        file_filter=None,
        prefer_file: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        candidates = list(self.symbols_by_qn.get(qn, []))
        if lang:
            candidates = [node for node in candidates if node["lang"] == lang]
        if file_filter:
            candidates = [node for node in candidates if file_filter(node["file"])]
        if not candidates:
            return None
        if prefer_file:
            local = [node for node in candidates if node["file"] == prefer_file]
            if local:
                return local[0]
        return candidates[0]

    # ================================================================== Python
    def resolve_python(self) -> None:
        py_facts = [fact for fact in self.facts if fact["lang"] == "python"]

        for fact in py_facts:
            path = fact["path"]
            module_qn = fact.get("module_qn") or ""
            module_node = self.module_by_file.get(path) or self.file_nodes.get(path)
            if module_node is None:
                continue
            bindings: Dict[str, Any] = {}
            wildcards: List[Dict[str, Any]] = []

            for imp in fact.get("imports", []):
                if imp.get("style") not in ("python_import", "python_from"):
                    continue
                src = imp["src"]
                line = imp.get("line", 1)
                target = imp.get("target") or ""
                if imp["style"] == "python_import":
                    base_mod = self.find_module(target, lang="python", prefer_path=path)
                    if base_mod:
                        self.add_edge(src, base_mod["id"], "imports", path, line, "exact")
                    else:
                        self.add_edge(src, None, "imports", path, line, "unresolved", target)
                    for item in imp.get("names", []):
                        alias = item.get("alias") or ""
                        if not alias:
                            continue
                        binding_target = item.get("binding_target") or target
                        mod = self.find_module(binding_target, lang="python", prefer_path=path)
                        if mod:
                            bindings[alias] = {"kind": "module", "module": mod}
                        else:
                            bindings[alias] = {"kind": "external", "target": binding_target}
                    continue

                # from ... import ...
                base_mod = self.find_module(target, lang="python", prefer_path=path)
                resolved_submodules: List[Dict[str, Any]] = []
                for item in imp.get("names", []):
                    orig = item.get("name") or ""
                    alias = item.get("alias") or orig
                    if orig == "*":
                        if base_mod:
                            wildcards.append(base_mod)
                        continue
                    sub_qn = f"{target}.{orig}" if target not in ("", ".") else orig
                    # Namespace packages have no __init__.py, so resolve a submodule even
                    # when the base package itself has no module node.
                    sub_mod = self.find_module(sub_qn, lang="python", prefer_path=path)
                    if sub_mod is not None:
                        bindings[alias] = {"kind": "module", "module": sub_mod}
                        resolved_submodules.append(sub_mod)
                    elif base_mod is not None:
                        bindings[alias] = {"kind": "symbol", "module": base_mod, "name": orig}
                    else:
                        bindings[alias] = {
                            "kind": "external",
                            "target": f"{target}.{orig}" if target else orig,
                        }
                if base_mod:
                    self.add_edge(src, base_mod["id"], "imports", path, line, "exact")
                elif not resolved_submodules:
                    self.add_edge(src, None, "imports", path, line, "unresolved", target or ".")
                seen_submodule_ids = {base_mod["id"]} if base_mod else set()
                for sub_mod in resolved_submodules:
                    if sub_mod["id"] not in seen_submodule_ids:
                        seen_submodule_ids.add(sub_mod["id"])
                        self.add_edge(src, sub_mod["id"], "imports", path, line, "exact")

            def module_prefix_lookup(parts: List[str]) -> Optional[Dict[str, Any]]:
                for size in range(len(parts) - 1, 0, -1):
                    mod_qn = ".".join(parts[:size])
                    mod = self.find_module(mod_qn, lang="python", prefer_path=path)
                    if mod is None:
                        continue
                    suffix = ".".join(parts[size:])
                    found = self.find_symbol_in_module(mod, suffix)
                    if found:
                        return found
                return None

            def resolve_expr(
                expr: str, src_node: Optional[Dict[str, Any]], context_class: Optional[str]
            ) -> Tuple[Optional[Dict[str, Any]], str]:
                parts = expr.split(".")
                name = parts[-1]
                if len(parts) == 1:
                    binding = bindings.get(name)
                    if binding is not None:
                        if binding["kind"] == "symbol":
                            found = self.find_symbol_in_module(binding["module"], binding["name"])
                            if found:
                                return found, "exact"
                            return None, "unresolved"
                        return None, "unresolved"

                    lexical: List[str] = []
                    if src_node is not None:
                        kind = src_node["kind"]
                        if kind in ("function", "method"):
                            prefix = src_node["qualified_name"]
                            while prefix:
                                lexical.append(prefix)
                                if prefix == module_qn or "." not in prefix:
                                    break
                                prefix = prefix.rsplit(".", 1)[0]
                        elif kind == "class":
                            lexical.extend([src_node["qualified_name"], module_qn])
                    if module_qn and module_qn not in lexical:
                        lexical.append(module_qn)
                    for prefix in lexical:
                        found = self.symbols_by_file_qn.get((path, f"{prefix}.{name}"))
                        if found:
                            return found, "exact"
                    for wildcard_mod in wildcards:
                        found = self.find_symbol_in_module(wildcard_mod, name)
                        if found:
                            return found, "exact"
                    found = self.unique_symbol(name, kinds=("function", "class"), lang="python")
                    if found:
                        return found, "name_match"
                    return None, "unresolved"

                base = parts[0]
                rest = parts[1:]
                suffix = ".".join(rest)
                if base in ("self", "cls") and context_class:
                    found = self.symbols_by_file_qn.get((path, f"{context_class}.{suffix}"))
                    if found:
                        return found, "exact"
                    found = self.unique_symbol(name, kinds=("method",), lang="python")
                    if found:
                        return found, "name_match"
                binding = bindings.get(base)
                if binding is not None:
                    if binding["kind"] == "module":
                        found = self.find_symbol_in_module(binding["module"], suffix)
                        if found:
                            return found, "exact"
                        found = module_prefix_lookup(parts)
                        if found:
                            return found, "exact"
                        return None, "unresolved"
                    if binding["kind"] == "symbol":
                        base_node = self.find_symbol_in_module(binding["module"], binding["name"])
                        if base_node:
                            found = self.symbols_by_file_qn.get(
                                (base_node["file"], f"{base_node['qualified_name']}.{suffix}")
                            )
                            if found:
                                return found, "exact"
                        return None, "unresolved"
                    return None, "unresolved"

                found = self.symbols_by_file_qn.get((path, f"{module_qn}.{expr}"))
                if found:
                    return found, "exact"
                found = module_prefix_lookup(parts)
                if found:
                    return found, "exact"
                found = self.unique_symbol(name, kinds=("method",), lang="python")
                if found:
                    return found, "name_match"
                found = self.unique_symbol(name, kinds=("function", "class"), lang="python")
                if found:
                    return found, "name_match"
                return None, "unresolved"

            for call in fact.get("calls", []):
                src = call["src"]
                src_node = self.nodes_by_id.get(src)
                target, resolution = resolve_expr(
                    call["expr"], src_node, call.get("context_class")
                )
                if target is not None:
                    self.add_edge(src, target["id"], "calls", path, call["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "calls", path, call["line"], "unresolved", call["expr"]
                    )

            for ref in fact.get("refs", []):
                src = ref["src"]
                src_node = self.nodes_by_id.get(src)
                target, resolution = resolve_expr(
                    ref["expr"], src_node, ref.get("context_class")
                )
                if target is not None:
                    self.add_edge(src, target["id"], "references", path, ref["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "references", path, ref["line"], "unresolved", ref["expr"]
                    )

            for inherit in fact.get("inherits", []):
                src = inherit["src"]
                src_node = self.nodes_by_id.get(src)
                target, resolution = resolve_expr(
                    inherit["expr"], src_node, inherit.get("context_class")
                )
                if target is not None:
                    self.add_edge(src, target["id"], "inherits", path, inherit["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "inherits", path, inherit["line"], "unresolved", inherit["expr"]
                    )

    # ================================================================== JS / TS
    JS_EXTENSIONS = (
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".json",
        ".md",
        ".markdown",
        ".yaml",
        ".yml",
    )

    def resolve_js_spec(self, path: str, spec: str) -> Optional[str]:
        if not spec or (not spec.startswith(".") and not spec.startswith("/")):
            return None
        if spec.startswith("/"):
            base = posixpath.normpath(spec.lstrip("/"))
        else:
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
        if base in (".", "..") or base.startswith("../"):
            return None
        candidates: List[str] = [base]
        root, ext = posixpath.splitext(base)
        if ext:
            for extension in self.JS_EXTENSIONS:
                candidates.append(root + extension)
        else:
            for extension in self.JS_EXTENSIONS:
                candidates.append(base + extension)
        for extension in self.JS_EXTENSIONS:
            candidates.append(posixpath.join(base, "index" + extension))
        for candidate in candidates:
            normalized = posixpath.normpath(candidate)
            if normalized in self.known_paths:
                return normalized
        return None

    def js_default_symbol(self, module_node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        target_file = module_node["file"]
        target_fact = self.facts_by_path.get(target_file, {})
        qn = target_fact.get("default_export")
        if qn:
            found = self.symbols_by_file_qn.get((target_file, qn))
            if found:
                return found
        return None

    def resolve_js(self) -> None:
        js_facts = [fact for fact in self.facts if fact["lang"] in ("javascript", "typescript")]

        for fact in js_facts:
            path = fact["path"]
            module_qn = fact.get("module_qn") or path
            module_node = self.module_by_file.get(path)
            if module_node is None:
                continue
            bindings: Dict[str, Any] = {}

            for imp in fact.get("imports", []):
                if imp.get("style") != "js":
                    continue
                src = imp["src"]
                line = imp.get("line", 1)
                spec = imp.get("spec") or ""
                target_file = self.resolve_js_spec(path, spec)
                target_mod = self.module_by_file.get(target_file) if target_file else None
                target_node = target_mod or (self.file_nodes.get(target_file) if target_file else None)
                if target_node is not None:
                    self.add_edge(src, target_node["id"], "imports", path, line, "exact")
                else:
                    self.add_edge(src, None, "imports", path, line, "unresolved", spec)
                if imp.get("reexport"):
                    continue
                for item in imp.get("names", []):
                    local = item.get("local")
                    if not local:
                        continue
                    if target_mod is None:
                        bindings[local] = {"kind": "external", "target": spec}
                        continue
                    kind = item.get("kind")
                    if kind == "namespace":
                        bindings[local] = {"kind": "namespace", "module": target_mod}
                    elif kind == "default":
                        bindings[local] = {"kind": "default", "module": target_mod}
                    else:
                        bindings[local] = {
                            "kind": "symbol",
                            "module": target_mod,
                            "name": item.get("imported") or local,
                        }

            def resolve_expr(
                expr: str, src_node: Optional[Dict[str, Any]], context_class: Optional[str]
            ) -> Tuple[Optional[Dict[str, Any]], str]:
                parts = expr.split(".")
                name = parts[-1]
                if len(parts) == 1:
                    binding = bindings.get(name)
                    if binding is not None:
                        if binding["kind"] == "symbol":
                            found = self.find_symbol_in_module(binding["module"], binding["name"])
                            if found:
                                return found, "exact"
                            return None, "unresolved"
                        if binding["kind"] == "default":
                            found = self.js_default_symbol(binding["module"])
                            if found:
                                return found, "exact"
                            return None, "unresolved"
                        return None, "unresolved"
                    found = self.symbols_by_file_qn.get((path, f"{module_qn}.{name}"))
                    if found and found["kind"] in ("function", "class", "struct", "trait"):
                        return found, "exact"
                    found = self.unique_symbol(
                        name,
                        kinds=("function", "class", "struct", "trait"),
                        langs=("javascript", "typescript"),
                    )
                    if found:
                        return found, "name_match"
                    return None, "unresolved"

                base = parts[0]
                suffix = ".".join(parts[1:])
                if base in ("this", "super", "self") and context_class:
                    found = self.symbols_by_file_qn.get((path, f"{context_class}.{suffix}"))
                    if found:
                        return found, "exact"
                    found = self.unique_symbol(
                        name, kinds=("method",), langs=("javascript", "typescript")
                    )
                    if found:
                        return found, "name_match"
                    return None, "unresolved"
                binding = bindings.get(base)
                if binding is not None:
                    if binding["kind"] == "namespace":
                        found = self.find_symbol_in_module(binding["module"], suffix)
                        if found:
                            return found, "exact"
                        return None, "unresolved"
                    if binding["kind"] == "symbol":
                        base_node = self.find_symbol_in_module(binding["module"], binding["name"])
                        if base_node:
                            found = self.symbols_by_file_qn.get(
                                (base_node["file"], f"{base_node['qualified_name']}.{suffix}")
                            )
                            if found:
                                return found, "exact"
                        return None, "unresolved"
                    if binding["kind"] == "default":
                        base_node = self.js_default_symbol(binding["module"])
                        if base_node:
                            found = self.symbols_by_file_qn.get(
                                (base_node["file"], f"{base_node['qualified_name']}.{suffix}")
                            )
                            if found:
                                return found, "exact"
                        return None, "unresolved"
                    return None, "unresolved"

                found = self.symbols_by_file_qn.get((path, f"{module_qn}.{expr}"))
                if found:
                    return found, "exact"
                found = self.unique_symbol(
                    name, kinds=("method",), langs=("javascript", "typescript")
                )
                if found:
                    return found, "name_match"
                found = self.unique_symbol(
                    name, kinds=("function", "class"), langs=("javascript", "typescript")
                )
                if found:
                    return found, "name_match"
                return None, "unresolved"

            for call in fact.get("calls", []):
                src = call["src"]
                src_node = self.nodes_by_id.get(src)
                target, resolution = resolve_expr(
                    call["expr"], src_node, call.get("context_class")
                )
                if target is not None:
                    self.add_edge(src, target["id"], "calls", path, call["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "calls", path, call["line"], "unresolved", call["expr"]
                    )

            for inherit in fact.get("inherits", []):
                src = inherit["src"]
                src_node = self.nodes_by_id.get(src)
                target, resolution = resolve_expr(
                    inherit["expr"], src_node, inherit.get("context_class")
                )
                if target is not None:
                    self.add_edge(src, target["id"], "inherits", path, inherit["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "inherits", path, inherit["line"], "unresolved", inherit["expr"]
                    )

    # ================================================================== Go
    def resolve_go(self) -> None:
        go_facts = [fact for fact in self.facts if fact["lang"] == "go"]
        go_packages: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for fact in go_facts:
            pdir = fact.get("package_dir") or ""
            go_packages[pdir].append(fact)
        for values in go_packages.values():
            values.sort(key=lambda item: item["path"])

        package_symbols: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        package_methods: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        for pdir, pkg_facts in go_packages.items():
            symbols_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            methods_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for pkg_fact in pkg_facts:
                for node in self.nodes_by_file.get(pkg_fact["path"], []):
                    if node["kind"] in ("function", "class", "struct", "trait"):
                        symbols_map[node["name"]].append(node)
                    elif node["kind"] == "method":
                        methods_map[node["name"]].append(node)
            package_symbols[pdir] = symbols_map
            package_methods[pdir] = methods_map

        def find_go_package(spec: str) -> Optional[str]:
            best: Optional[str] = None
            for pdir, pkg_facts in go_packages.items():
                if not pdir:
                    continue
                pkg_name = (pkg_facts[0].get("package") or pdir.rsplit("/", 1)[-1]).strip()
                if (
                    spec == pdir
                    or spec.endswith("/" + pdir)
                    or spec == pkg_name
                    or spec.endswith("/" + pkg_name)
                ):
                    if best is None or len(pdir) > len(best):
                        best = pdir
            return best

        # Cross-file receiver methods become contains edges once all type nodes exist.
        for fact in go_facts:
            path = fact["path"]
            for pending in fact.get("pending_contains", []):
                pdir = pending.get("package_dir") or ""
                candidates = package_symbols.get(pdir, {}).get(pending.get("src_type"), [])
                type_nodes = [node for node in candidates if node["kind"] in ("struct", "class", "trait")]
                if type_nodes:
                    self.add_edge(
                        type_nodes[0]["id"], pending["dst"], "contains", path, pending["line"], "exact"
                    )
                elif self.module_by_file.get(path):
                    self.add_edge(
                        self.module_by_file[path]["id"],
                        pending["dst"],
                        "defines",
                        path,
                        pending["line"],
                        "exact",
                    )

        for fact in go_facts:
            path = fact["path"]
            pdir = fact.get("package_dir") or ""
            module_node = self.module_by_file.get(path)
            if module_node is None:
                continue
            bindings: Dict[str, Any] = {}
            for imp in fact.get("imports", []):
                if imp.get("style") != "go":
                    continue
                src = imp["src"]
                spec = imp.get("spec") or ""
                alias = imp.get("alias")
                line = imp.get("line", 1)
                target_dir = find_go_package(spec)
                if target_dir is not None:
                    target_fact = go_packages[target_dir][0]
                    target_mod = self.module_by_file.get(target_fact["path"])
                    if target_mod is not None:
                        self.add_edge(src, target_mod["id"], "imports", path, line, "exact")
                    if alias not in ("_", "."):
                        pkg_name = target_fact.get("package") or target_dir.rsplit("/", 1)[-1]
                        local = alias or spec.rsplit("/", 1)[-1]
                        bindings[local] = {"kind": "package", "dir": target_dir}
                        if alias is None and pkg_name:
                            bindings[pkg_name] = {"kind": "package", "dir": target_dir}
                else:
                    self.add_edge(src, None, "imports", path, line, "unresolved", spec)
                    if alias not in ("_", "."):
                        local = alias or spec.rsplit("/", 1)[-1]
                        bindings[local] = {"kind": "external", "target": spec}

            def resolve_expr(expr: str) -> Tuple[Optional[Dict[str, Any]], str]:
                parts = expr.split(".")
                name = parts[-1]
                if len(parts) == 1:
                    candidates = package_symbols.get(pdir, {}).get(name, [])
                    if candidates:
                        local = [node for node in candidates if node["file"] == path]
                        chosen = local[0] if local else candidates[0]
                        if chosen["kind"] in ("function", "class", "struct", "trait"):
                            return chosen, "exact"
                    found = self.unique_symbol(
                        name, kinds=("function", "class", "struct", "trait"), lang="go"
                    )
                    if found:
                        return found, "name_match"
                    return None, "unresolved"

                base = parts[0]
                binding = bindings.get(base)
                if binding is not None:
                    if binding["kind"] == "package":
                        if len(parts) == 2:
                            candidates = package_symbols.get(binding["dir"], {}).get(parts[1], [])
                            if candidates:
                                return candidates[0], "exact"
                        return None, "unresolved"
                    return None, "unresolved"

                local_methods = package_methods.get(pdir, {}).get(name, [])
                if len(local_methods) == 1:
                    return local_methods[0], "name_match"
                found = self.unique_symbol(name, kinds=("method",), lang="go")
                if found:
                    return found, "name_match"
                return None, "unresolved"

            for call in fact.get("calls", []):
                src = call["src"]
                target, resolution = resolve_expr(call["expr"])
                if target is not None:
                    self.add_edge(src, target["id"], "calls", path, call["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "calls", path, call["line"], "unresolved", call["expr"]
                    )

    # ================================================================== Rust
    def resolve_rust(self) -> None:
        rust_facts = [fact for fact in self.facts if fact["lang"] == "rust"]
        crate_roots: Dict[str, str] = {}
        for fact in rust_facts:
            filename = fact["path"].rsplit("/", 1)[-1]
            if filename in ("main.rs", "lib.rs"):
                crate_dir = fact["path"].rsplit("/", 1)[0] if "/" in fact["path"] else ""
                crate_roots[crate_dir] = fact.get("module_qn") or "crate"

        def crate_info(path: str, module_qn: str) -> Tuple[str, str]:
            best_dir: Optional[str] = None
            for cdir in crate_roots:
                if cdir == "" or path.startswith(cdir + "/"):
                    if best_dir is None or len(cdir) > len(best_dir):
                        best_dir = cdir
            if best_dir is not None:
                return best_dir, crate_roots[best_dir]
            top = module_qn.split("::")[0] if module_qn else "crate"
            return module_qn.rsplit("/", 1)[0] if "/" in module_qn else "", top

        def expand_path(expr: str, module_qn: str, root_qn: str) -> str:
            value = expr.strip().lstrip(":")
            if value == "crate":
                return root_qn
            if value.startswith("crate::"):
                return f"{root_qn}::{value[len('crate::'):]}"
            if value == "self":
                return module_qn
            if value.startswith("self::"):
                return f"{module_qn}::{value[len('self::'):]}"
            if value == "super" or value.startswith("super::"):
                base = module_qn
                rest = value
                while rest == "super" or rest.startswith("super::"):
                    if "::" in base:
                        base = base.rsplit("::", 1)[0]
                    rest = rest[len("super::"):] if rest.startswith("super::") else ""
                return f"{base}::{rest}" if rest else base
            return f"{root_qn}::{value}" if root_qn else value

        def find_rust_module(
            qn: str, crate_dir: str, prefer_path: str
        ) -> Optional[Dict[str, Any]]:
            return self.find_module(
                qn, lang="rust", prefer_path=prefer_path, crate_dir=crate_dir
            )

        def find_rust_symbol(
            qn: str, crate_dir: str, prefer_file: Optional[str] = None
        ) -> Optional[Dict[str, Any]]:
            return self.find_symbol_by_qn(
                qn,
                lang="rust",
                file_filter=lambda file: _is_under(file, crate_dir),
                prefer_file=prefer_file,
            )

        def lookup_path(
            expanded: str, crate_dir: str, prefer_path: str
        ) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
            parts = expanded.split("::")
            for size in range(len(parts) - 1, 0, -1):
                mod_qn = "::".join(parts[:size])
                mod = find_rust_module(mod_qn, crate_dir, prefer_path)
                if mod is None:
                    continue
                suffix = "::".join(parts[size:])
                found = find_rust_symbol(f"{mod_qn}::{suffix}", crate_dir, prefer_file=mod["file"])
                if found:
                    return found, mod
            return None

        for fact in rust_facts:
            path = fact["path"]
            module_qn = fact.get("module_qn") or "crate"
            module_node = self.module_by_file.get(path)
            if module_node is None:
                continue
            crate_dir, root_qn = crate_info(path, module_qn)
            bindings: Dict[str, Any] = {}
            wildcards: List[Dict[str, Any]] = []

            for imp in fact.get("imports", []):
                style = imp.get("style")
                src = imp["src"]
                line = imp.get("line", 1)
                if style == "rust_mod":
                    name = imp.get("target") or ""
                    child_qn = f"{module_qn}::{name}" if module_qn else name
                    child = find_rust_module(child_qn, crate_dir, path)
                    if child is not None:
                        self.add_edge(src, child["id"], "imports", path, line, "exact")
                        bindings[name] = {"kind": "module", "module": child}
                    else:
                        self.add_edge(src, None, "imports", path, line, "unresolved", name)
                        bindings[name] = {"kind": "external", "target": name}
                    continue
                if style != "rust_use":
                    continue
                for entry in imp.get("paths", []):
                    raw_path = entry.get("path") or ""
                    alias = entry.get("alias")
                    glob = bool(entry.get("glob"))
                    expanded = expand_path(raw_path, module_qn, root_qn)
                    local = alias if alias and alias != "*" else raw_path.split("::")[-1]
                    if alias == "*" or glob:
                        target_mod = find_rust_module(expanded, crate_dir, path)
                        if target_mod is not None:
                            self.add_edge(src, target_mod["id"], "imports", path, line, "exact")
                            wildcards.append(target_mod)
                        else:
                            self.add_edge(src, None, "imports", path, line, "unresolved", raw_path)
                        continue
                    symbol_lookup = lookup_path(expanded, crate_dir, path)
                    if symbol_lookup is not None:
                        symbol, dep_mod = symbol_lookup
                        self.add_edge(src, dep_mod["id"], "imports", path, line, "exact")
                        if local:
                            bindings[local] = {"kind": "symbol", "node": symbol}
                        continue
                    dep_mod = find_rust_module(expanded, crate_dir, path)
                    if dep_mod is not None:
                        self.add_edge(src, dep_mod["id"], "imports", path, line, "exact")
                        if local:
                            bindings[local] = {"kind": "module", "module": dep_mod}
                        continue
                    self.add_edge(src, None, "imports", path, line, "unresolved", raw_path)
                    if local:
                        bindings[local] = {"kind": "external", "target": raw_path}

            def resolve_type_name(expr: str) -> Tuple[Optional[Dict[str, Any]], str]:
                expr = expr.strip().lstrip(":")
                simple = EXPR_SPLIT_RE.split(expr)[-1]
                first = EXPR_SPLIT_RE.split(expr)[0]
                binding = bindings.get(first)
                if binding is not None:
                    if binding["kind"] == "symbol":
                        if EXPR_SPLIT_RE.search(expr) is None:
                            return binding["node"], "exact"
                        found = find_rust_symbol(
                            f"{binding['node']['qualified_name']}::{simple}", crate_dir, path
                        )
                        if found:
                            return found, "exact"
                        return None, "unresolved"
                    if binding["kind"] == "module":
                        expanded = f"{binding['module']['qualified_name']}::{simple}"
                        found = find_rust_symbol(expanded, crate_dir, path)
                        if found:
                            return found, "exact"
                        return None, "unresolved"
                    return None, "unresolved"
                local = find_rust_symbol(f"{module_qn}::{simple}", crate_dir, path)
                if local and local["kind"] in ("struct", "trait", "class"):
                    return local, "exact"
                expanded = expand_path(expr, module_qn, root_qn)
                found = lookup_path(expanded, crate_dir, path)
                if found and found[0]["kind"] in ("struct", "trait", "class"):
                    return found[0], "exact"
                unique = self.unique_symbol(simple, kinds=("trait", "struct", "class"), lang="rust")
                if unique:
                    return unique, "name_match"
                return None, "unresolved"

            def resolve_expr(
                expr: str, context_class: Optional[str]
            ) -> Tuple[Optional[Dict[str, Any]], str]:
                name = EXPR_SPLIT_RE.split(expr)[-1]
                if "." in expr:
                    parts = expr.split(".")
                    if parts[0] == "self" and len(parts) == 2 and context_class:
                        found = find_rust_symbol(
                            f"{context_class}::{parts[1]}", crate_dir, prefer_file=path
                        )
                        if found:
                            return found, "exact"
                    methods_in_crate = [
                        node
                        for node in self.methods_by_name.get(name, [])
                        if _is_under(node["file"], crate_dir)
                    ]
                    if len(methods_in_crate) == 1:
                        return methods_in_crate[0], "name_match"
                    unique = self.unique_symbol(name, kinds=("method",), lang="rust")
                    if unique:
                        return unique, "name_match"
                    return None, "unresolved"

                if "::" in expr:
                    parts = expr.split("::")
                    first = parts[0]
                    binding = bindings.get(first)
                    if binding is not None:
                        if binding["kind"] == "symbol":
                            base_node = binding["node"]
                            if len(parts) == 1:
                                return base_node, "exact"
                            rest = "::".join(parts[1:])
                            found = find_rust_symbol(
                                f"{base_node['qualified_name']}::{rest}", crate_dir, path
                            )
                            if found:
                                return found, "exact"
                            return None, "unresolved"
                        if binding["kind"] == "module":
                            rest = "::".join(parts[1:])
                            found = find_rust_symbol(
                                f"{binding['module']['qualified_name']}::{rest}",
                                crate_dir,
                                prefer_file=binding["module"]["file"],
                            )
                            if found:
                                return found, "exact"
                            return None, "unresolved"
                        return None, "unresolved"

                    candidates: List[str] = []
                    if first in ("crate", "self", "super"):
                        candidates.append(expand_path(expr, module_qn, root_qn))
                    else:
                        candidates.append(f"{module_qn}::{expr}")
                        candidates.append(f"{root_qn}::{expr}")
                    for candidate in candidates:
                        found = lookup_path(candidate, crate_dir, path)
                        if found:
                            return found[0], "exact"
                    return None, "unresolved"

                binding = bindings.get(name)
                if binding is not None:
                    if binding["kind"] == "symbol":
                        return binding["node"], "exact"
                    return None, "unresolved"
                local = find_rust_symbol(f"{module_qn}::{name}", crate_dir, prefer_file=path)
                if local and local["kind"] in ("function", "struct", "trait", "class"):
                    return local, "exact"
                for wildcard_mod in wildcards:
                    found = self.find_symbol_in_module(wildcard_mod, name)
                    if found:
                        return found, "exact"
                found = self.unique_symbol(
                    name, kinds=("function", "struct", "trait", "class"), lang="rust"
                )
                if found:
                    return found, "name_match"
                return None, "unresolved"

            for call in fact.get("calls", []):
                src = call["src"]
                target, resolution = resolve_expr(call["expr"], call.get("context_class"))
                if target is not None:
                    self.add_edge(src, target["id"], "calls", path, call["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "calls", path, call["line"], "unresolved", call["expr"]
                    )

            for inherit in fact.get("inherits", []):
                src = inherit["src"]
                target, resolution = resolve_type_name(inherit["expr"])
                if target is not None:
                    self.add_edge(src, target["id"], "inherits", path, inherit["line"], resolution)
                else:
                    self.add_edge(
                        src, None, "inherits", path, inherit["line"], "unresolved", inherit["expr"]
                    )

    # ================================================================== C / C++
    def resolve_c(self) -> None:
        c_facts = [fact for fact in self.facts if fact["lang"] in ("c", "cpp")]
        for fact in c_facts:
            path = fact["path"]
            module_qn = fact.get("module_qn") or path
            module_node = self.module_by_file.get(path)
            if module_node is None:
                continue

            for imp in fact.get("imports", []):
                if imp.get("style") != "c_include":
                    continue
                src = imp["src"]
                spec = imp.get("spec") or ""
                system = bool(imp.get("system"))
                line = imp.get("line", 1)
                target_path: Optional[str] = None
                if not system:
                    base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
                    for candidate in (base, posixpath.normpath(spec)):
                        if candidate in self.known_paths:
                            target_path = candidate
                            break
                else:
                    if spec in self.known_paths:
                        target_path = spec
                    else:
                        suffix_matches = sorted(
                            item for item in self.known_paths if item.endswith("/" + spec)
                        )
                        if len(suffix_matches) == 1:
                            target_path = suffix_matches[0]
                target_node = (
                    self.module_by_file.get(target_path) or self.file_nodes.get(target_path)
                    if target_path
                    else None
                )
                if target_node is not None:
                    self.add_edge(src, target_node["id"], "imports", path, line, "exact")
                else:
                    self.add_edge(src, None, "imports", path, line, "unresolved", spec)

            for call in fact.get("calls", []):
                src = call["src"]
                expr = call["expr"]
                parts = expr.split(".")
                name = parts[-1]
                target: Optional[Dict[str, Any]] = None
                resolution = "unresolved"
                if len(parts) == 1:
                    target = self.symbols_by_file_qn.get((path, f"{module_qn}.{name}"))
                    if target:
                        resolution = "exact"
                if target is None:
                    target = self.unique_symbol(name, kinds=("function",), langs=("c", "cpp"))
                    if target:
                        resolution = "name_match"
                if target is not None:
                    self.add_edge(src, target["id"], "calls", path, call["line"], resolution)
                else:
                    self.add_edge(src, None, "calls", path, call["line"], "unresolved", expr)

    # ================================================================== Docs
    def resolve_docs(self) -> None:
        for fact in self.facts:
            if fact["lang"] not in ("markdown", "json", "yaml"):
                continue
            path = fact["path"]
            for ref in fact.get("refs", []):
                src = ref["src"]
                expr = (ref.get("expr") or "").strip()
                target_path: Optional[str] = None
                if expr and not expr.startswith("/"):
                    candidate = posixpath.normpath(
                        posixpath.join(posixpath.dirname(path), expr)
                    )
                    if candidate in self.known_paths:
                        target_path = candidate
                target_node = (
                    self.file_nodes.get(target_path) or self.module_by_file.get(target_path)
                    if target_path
                    else None
                )
                if target_node is not None:
                    self.add_edge(src, target_node["id"], "references", path, ref["line"], "exact")
                else:
                    self.add_edge(
                        src, None, "references", path, ref["line"], "unresolved", expr or "?"
                    )

    # ================================================================== run
    def run(self) -> Dict[str, Any]:
        for fact in self.facts:
            for edge in fact.get("local_edges", []):
                if edge["src"] in self.nodes_by_id and edge.get("dst") in self.nodes_by_id:
                    self.add_edge(
                        edge["src"],
                        edge.get("dst"),
                        edge["kind"],
                        edge.get("file") or fact["path"],
                        edge.get("line", 1),
                        edge.get("resolution", "exact"),
                        edge.get("target"),
                    )

        self.resolve_python()
        self.resolve_js()
        self.resolve_go()
        self.resolve_rust()
        self.resolve_c()
        self.resolve_docs()

        nodes = sorted(self.nodes_by_id.values(), key=node_sort_key)
        edges = dedupe_edges(self.edges)

        nodes_by_kind = {kind: 0 for kind in KINDS}
        nodes_by_lang: Dict[str, int] = defaultdict(int)
        for node in nodes:
            if node["kind"] in nodes_by_kind:
                nodes_by_kind[node["kind"]] += 1
            else:
                nodes_by_kind[node["kind"]] = 1
            nodes_by_lang[node["lang"]] += 1
        edges_by_kind = {kind: 0 for kind in EDGE_KINDS}
        edges_by_resolution = {resolution: 0 for resolution in RESOLUTIONS}
        for edge in edges:
            edges_by_kind[edge["kind"]] = edges_by_kind.get(edge["kind"], 0) + 1
            edges_by_resolution[edge["resolution"]] = (
                edges_by_resolution.get(edge["resolution"], 0) + 1
            )

        stats = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes_by_kind": nodes_by_kind,
            "nodes_by_lang": dict(sorted(nodes_by_lang.items())),
            "edges_by_kind": edges_by_kind,
            "edges_by_resolution": edges_by_resolution,
        }
        return {"nodes": nodes, "edges": edges, "stats": stats}


def resolve_graph(facts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Resolve facts from every indexed file into sorted nodes and edges."""
    return GraphResolver(facts).run()
