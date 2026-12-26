"""Repository walker with basic .gitignore support and --exclude patterns."""

from __future__ import annotations

import fnmatch
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .model import detect_language

BUILTIN_IGNORED_DIRS = {
    ".git",
    ".skein",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
}


@dataclass(frozen=True)
class IgnoreRule:
    base: str
    negated: bool
    dir_only: bool
    anchored: bool
    has_slash: bool
    regex: re.Pattern


def _glob_to_regex(pattern: str) -> re.Pattern:
    out: List[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        char = pattern[i]
        if char == "\\":
            # A backslash quotes the next character (git wildmatch).
            if i + 1 < n:
                out.append(re.escape(pattern[i + 1]))
                i += 2
            else:
                out.append(re.escape("\\"))
                i += 1
            continue
        if char == "*":
            j = i
            while j < n and pattern[j] == "*":
                j += 1
            at_segment_start = i == 0 or pattern[i - 1] == "/"
            if j - i == 2 and at_segment_start and (j == n or pattern[j] == "/"):
                # "**" is only special as a whole path segment: leading "**/",
                # trailing "/**" and "/**/" cross directories. Any other run
                # of asterisks stays inside a single path component.
                if j == n:
                    out.append(".*")
                    i = j
                else:
                    out.append("(?:.*/)?")
                    i = j + 1
                continue
            out.append("[^/]*")
            i = j
            continue
        if char == "?":
            out.append("[^/]")
            i += 1
            continue
        if char == "[":
            j = i + 1
            negated_class = j < n and pattern[j] == "!"
            if negated_class:
                j += 1
            body_start = j
            if j < n and pattern[j] == "]":
                j += 1
            while j < n:
                if pattern[j] == "\\":
                    j += 2
                    continue
                if pattern[j] == "]":
                    break
                j += 1
            if j >= n:
                # Git's wildmatch aborts on an unterminated class: the pattern
                # matches nothing instead of crashing or matching a literal "[".
                return re.compile(r"(?!)")
            class_out: List[str] = []
            k = body_start
            while k < j:
                ch = pattern[k]
                if ch == "\\" and k + 1 < j:
                    class_out.append(re.escape(pattern[k + 1]))
                    k += 2
                    continue
                if ch in "\\]^[":
                    class_out.append("\\" + ch)
                else:
                    class_out.append(ch)
                k += 1
            out.append("[" + ("^" if negated_class else "") + "".join(class_out) + "]")
            i = j + 1
            continue
        out.append(re.escape(char))
        i += 1
    return re.compile("^" + "".join(out) + "$")


def _strip_trailing_spaces(line: str) -> str:
    """Strip trailing whitespace, keeping spaces quoted with a backslash."""
    end = len(line)
    while end > 0 and line[end - 1] in " \t":
        backslashes = 0
        probe = end - 2
        while probe >= 0 and line[probe] == "\\":
            backslashes += 1
            probe -= 1
        if backslashes % 2 == 1:
            break
        end -= 1
    return line[:end]


def parse_gitignore_line(raw: str, base: str) -> Optional[IgnoreRule]:
    line = raw.rstrip("\r\n")
    line = _strip_trailing_spaces(line)
    if not line or line.startswith("#"):
        return None
    negated = False
    if line.startswith("!"):
        negated = True
        line = line[1:]
    if not line:
        return None
    dir_only = line.endswith("/")
    line = line.rstrip("/")
    if not line:
        return None
    anchored = line.startswith("/")
    if anchored:
        line = line[1:]
    if line.startswith("./"):
        line = line[2:]
    if not line:
        return None
    has_slash = "/" in line
    return IgnoreRule(
        base=base,
        negated=negated,
        dir_only=dir_only,
        anchored=anchored,
        has_slash=has_slash,
        regex=_glob_to_regex(line),
    )


def load_gitignore(directory: Path, base: str) -> List[IgnoreRule]:
    path = directory / ".gitignore"
    rules: List[IgnoreRule] = []
    if not path.is_file():
        return rules
    try:
        content = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return rules
    for line in content.splitlines():
        rule = parse_gitignore_line(line, base)
        if rule is not None:
            rules.append(rule)
    return rules


def _is_within_base(rel_path: str, base: str) -> bool:
    if base == "":
        return True
    return rel_path == base or rel_path.startswith(base + "/")


def rule_matches(rule: IgnoreRule, rel_path: str, is_dir: bool = False) -> bool:
    if not _is_within_base(rel_path, rule.base):
        return False
    rel = rel_path[len(rule.base) + 1 :] if rule.base else rel_path
    if not rel:
        return False
    parts = rel.split("/")
    if rule.has_slash or rule.anchored:
        targets = []
        if is_dir or not rule.dir_only:
            targets.append(rel)
        for index in range(1, len(parts)):
            targets.append("/".join(parts[:index]))
        return any(rule.regex.match(target) for target in targets)
    candidates = parts if is_dir else (parts[:-1] if rule.dir_only else parts)
    return any(rule.regex.match(part) for part in candidates)


def is_gitignored(rel_path: str, rules: Sequence[IgnoreRule], is_dir: bool = False) -> bool:
    ignored = False
    for rule in rules:
        if rule_matches(rule, rel_path, is_dir):
            ignored = not rule.negated
    return ignored


def _normalize_cli_pattern(pattern: str) -> Tuple[str, bool]:
    normalized = pattern.replace("\\", "/").strip()
    if normalized.startswith("./"):
        normalized = normalized[2:]
    dir_like = normalized.endswith("/")
    normalized = normalized.rstrip("/")
    return normalized, dir_like


def cli_excluded(rel_path: str, patterns: Sequence[str]) -> bool:
    """Apply --exclude patterns (gitignore-style globs, repeated allowed)."""
    parts = rel_path.split("/")
    for raw in patterns:
        pattern, dir_like = _normalize_cli_pattern(raw)
        if not pattern:
            continue
        if "/" not in pattern:
            candidates = parts[:-1] if dir_like else parts
            if any(fnmatch.fnmatchcase(part, pattern) for part in candidates):
                return True
            continue
        if fnmatch.fnmatchcase(rel_path, pattern):
            return True
        if rel_path == pattern or rel_path.startswith(pattern + "/"):
            return True
        for index in range(1, len(parts)):
            prefix = "/".join(parts[:index])
            if fnmatch.fnmatchcase(prefix, pattern):
                return True
    return False


def _is_junction_or_reparse(entry: os.DirEntry) -> bool:
    """Detect NTFS junctions / reparse-point directories before descending.

    On Python 3.12+ ``DirEntry.is_junction()`` exists; on older Windows Pythons
    the reparse-point file attribute is checked via ``lstat``. Symlinked
    directories are already excluded by ``is_dir(follow_symlinks=False)``.
    """
    is_junction = getattr(entry, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    if os.name == "nt":
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            return True
        attributes = getattr(info, "st_file_attributes", 0)
        if attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            return True
    return False


def _real_dir_key(path: str | Path) -> Optional[str]:
    """Canonical filesystem identity for loop/alias detection."""
    try:
        return os.path.normcase(os.path.realpath(os.fspath(path)))
    except OSError:
        return None


def discover_files(root: Path, exclude: Optional[Sequence[str]] = None) -> List[str]:
    """Return sorted POSIX relative paths of indexable files.

    Directory junctions/reparse points are never followed and every traversed
    directory is tracked by its resolved real path, so loops cannot duplicate
    files even on older Pythons or POSIX hosts with symlinked ancestors.
    """
    root = Path(root).resolve()
    exclude_patterns = list(exclude or [])
    found: List[str] = []
    visited_real_dirs = set()
    root_key = _real_dir_key(root)
    if root_key is not None:
        visited_real_dirs.add(root_key)

    def walk(directory: Path, rel_dir: str, inherited_rules: List[IgnoreRule]) -> None:
        rules = list(inherited_rules)
        rules.extend(load_gitignore(directory, rel_dir))
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            rel_path = f"{rel_dir}/{name}" if rel_dir else name
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if name in BUILTIN_IGNORED_DIRS:
                    continue
                if _is_junction_or_reparse(entry):
                    continue
                # Prune only when the directory itself is ignored. Probing a
                # child path would also prune directories that merely contain
                # ignored files (e.g. "build/*"), dropping negated children
                # such as "!build/keep.py" that git still tracks.
                if is_gitignored(rel_path, rules, is_dir=True) or cli_excluded(rel_path + "/__skein_probe__", exclude_patterns):
                    continue
                real_key = _real_dir_key(entry.path)
                if real_key is not None:
                    if real_key in visited_real_dirs:
                        continue
                    visited_real_dirs.add(real_key)
                walk(Path(entry.path), rel_path, rules)
            elif entry.is_file(follow_symlinks=False):
                if detect_language(rel_path) is None:
                    continue
                if is_gitignored(rel_path, rules) or cli_excluded(rel_path, exclude_patterns):
                    continue
                found.append(rel_path)

    walk(root, "", [])
    found.sort()
    return found
