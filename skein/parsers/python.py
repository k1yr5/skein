"""Python extractor built on the standard-library ast module."""

from __future__ import annotations

import ast
from typing import Any, Dict, List, Optional, Tuple

from ..model import base_fact, make_edge, make_node
from .common import count_lines


def python_module_qn(path: str) -> Tuple[str, bool]:
    """Return (dotted module name, is_package) for a POSIX relative .py path."""
    parts = path.split("/")
    filename = parts[-1]
    stem = filename.rsplit(".", 1)[0]
    is_package = stem == "__init__"
    if is_package:
        mod_parts = parts[:-1]
    else:
        mod_parts = parts[:-1] + [stem]
    cleaned = [part.replace("-", "_") for part in mod_parts if part not in ("", ".")]
    qn = ".".join(cleaned) if cleaned else stem
    return qn, is_package


def _expr_chain(node: ast.AST) -> Optional[str]:
    """Turn a Name/Attribute chain into a dotted string, or None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = _expr_chain(node.value)
        if left:
            return f"{left}.{node.attr}"
        return None
    if isinstance(node, ast.Subscript):
        return _expr_chain(node.value)
    return None


def _decorator_expr(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Call):
        return _expr_chain(node.func)
    return _expr_chain(node)


def parse_python(path: str, text: str) -> Dict[str, Any]:
    lang = "python"
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    end = max(1, line_count)
    file_node = fact["nodes"][0]
    module_qn, is_package = python_module_qn(path)
    module_node = make_node(
        path,
        lang,
        "module",
        module_qn.split(".")[-1],
        module_qn,
        min(1, end),
        end,
    )
    fact["module_qn"] = module_qn
    fact["module_id"] = module_node["id"]
    fact["is_package"] = is_package
    fact["nodes"].append(module_node)
    fact["local_edges"].append(
        make_edge(file_node["id"], module_node["id"], "contains", path, 1, "exact")
    )

    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError as exc:
        fact["error"] = f"SyntaxError: {exc.msg} (line {exc.lineno})"
        return fact
    except (ValueError, RecursionError) as exc:
        fact["error"] = f"{type(exc).__name__}: {exc}"
        return fact

    nodes: List[Dict[str, Any]] = fact["nodes"]
    local_edges: List[Dict[str, Any]] = fact["local_edges"]
    imports: List[Dict[str, Any]] = fact["imports"]
    calls: List[Dict[str, Any]] = fact["calls"]
    inherits: List[Dict[str, Any]] = fact["inherits"]
    refs: List[Dict[str, Any]] = fact["refs"]
    seen_ids = {node["id"] for node in nodes}

    def add_node(node: Dict[str, Any]) -> bool:
        if node["id"] in seen_ids:
            return False
        seen_ids.add(node["id"])
        nodes.append(node)
        return True

    def relative_import_base(node: ast.ImportFrom) -> str:
        module = node.module or ""
        level = node.level or 0
        if level == 0:
            return module
        module_parts = module_qn.split(".") if module_qn else []
        if is_package:
            package_parts = list(module_parts)
        else:
            package_parts = module_parts[:-1] if len(module_parts) > 1 else []
        up = level - 1
        if up > 0:
            package_parts = package_parts[:-up] if up <= len(package_parts) else []
        base_parts = list(package_parts)
        if module:
            base_parts.extend(part for part in module.split(".") if part)
        return ".".join(base_parts)

    def visit_import(node: ast.AST, scope_id: str) -> None:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Import):
            for alias in node.names:
                full = alias.name
                local = alias.asname or full.split(".")[0]
                imports.append(
                    {
                        "src": scope_id,
                        "style": "python_import",
                        "target": full,
                        "line": line,
                        "names": [
                            {
                                "name": None,
                                "alias": local,
                                "kind": "module",
                                "binding_target": full,
                            }
                        ],
                    }
                )
        elif isinstance(node, ast.ImportFrom):
            base = relative_import_base(node)
            names = []
            for alias in node.names:
                if alias.name == "*":
                    names.append({"name": "*", "alias": "*", "kind": "star"})
                else:
                    names.append(
                        {
                            "name": alias.name,
                            "alias": alias.asname or alias.name,
                            "kind": "from",
                        }
                    )
            imports.append(
                {
                    "src": scope_id,
                    "style": "python_from",
                    "target": base or ".",
                    "line": line,
                    "level": node.level or 0,
                    "names": names,
                }
            )

    def visit(
        node: ast.AST,
        scope_id: str,
        scope_qn: str,
        scope_kind: str,
        class_qn: Optional[str],
    ) -> None:
        if isinstance(node, ast.Import):
            visit_import(node, scope_id)
            return
        if isinstance(node, ast.ImportFrom):
            visit_import(node, scope_id)
            return
        if isinstance(node, ast.ClassDef):
            decorators = list(node.decorator_list)
            start = min([node.lineno] + [d.lineno for d in decorators])
            end_line = getattr(node, "end_lineno", None) or node.lineno
            qn = f"{scope_qn}.{node.name}"
            class_node = make_node(path, lang, "class", node.name, qn, start, end_line)
            added = add_node(class_node)
            if added:
                relation = "defines" if scope_kind == "module" else "contains"
                local_edges.append(
                    make_edge(scope_id, class_node["id"], relation, path, node.lineno, "exact")
                )
                for dec in decorators:
                    expr = _decorator_expr(dec)
                    if expr:
                        refs.append(
                            {
                                "src": class_node["id"],
                                "expr": expr,
                                "name": expr.split(".")[-1],
                                "line": dec.lineno,
                                "context_class": None,
                            }
                        )
                for base in node.bases:
                    expr = _expr_chain(base)
                    if expr:
                        inherits.append(
                            {
                                "src": class_node["id"],
                                "expr": expr,
                                "name": expr.split(".")[-1],
                                "line": getattr(base, "lineno", node.lineno),
                                "context_class": qn,
                            }
                        )
            for stmt in node.body:
                visit(stmt, class_node["id"], qn, "class", qn)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = list(node.decorator_list)
            start = min([node.lineno] + [d.lineno for d in decorators])
            end_line = getattr(node, "end_lineno", None) or node.lineno
            kind = "method" if scope_kind == "class" else "function"
            qn = f"{scope_qn}.{node.name}"
            func_node = make_node(path, lang, kind, node.name, qn, start, end_line)
            added = add_node(func_node)
            if added:
                relation = "defines" if scope_kind == "module" else "contains"
                local_edges.append(
                    make_edge(scope_id, func_node["id"], relation, path, node.lineno, "exact")
                )
                for dec in decorators:
                    expr = _decorator_expr(dec)
                    if expr:
                        refs.append(
                            {
                                "src": func_node["id"],
                                "expr": expr,
                                "name": expr.split(".")[-1],
                                "line": dec.lineno,
                                "context_class": None,
                            }
                        )
            child_class_qn = scope_qn if kind == "method" else class_qn
            # Default argument expressions execute in the enclosing scope.
            for default in list(node.args.defaults) + [
                item for item in node.args.kw_defaults if item is not None
            ]:
                visit(default, scope_id, scope_qn, scope_kind, class_qn)
            for stmt in node.body:
                visit(stmt, func_node["id"], qn, kind, child_class_qn)
            return
        if isinstance(node, ast.Call):
            expr = _expr_chain(node.func)
            if expr:
                calls.append(
                    {
                        "src": scope_id,
                        "expr": expr,
                        "name": expr.split(".")[-1],
                        "line": getattr(node, "lineno", 1),
                        "context_class": class_qn,
                    }
                )
        for child in ast.iter_child_nodes(node):
            visit(child, scope_id, scope_qn, scope_kind, class_qn)

    for stmt in tree.body:
        visit(stmt, module_node["id"], module_qn, "module", None)

    return fact
