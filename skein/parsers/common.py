"""Small text helpers shared by the regex/brace language scanners."""

from __future__ import annotations

import bisect
import re
from typing import Dict, List


def line_index(text: str) -> List[int]:
    """Offsets at which each 1-based line starts."""
    starts = [0]
    for match in re.finditer("\n", text):
        starts.append(match.end())
    return starts


def line_at(starts: List[int], offset: int) -> int:
    """1-based line number for a character offset."""
    if offset < 0:
        return 1
    return bisect.bisect_right(starts, offset)


def count_lines(text: str) -> int:
    """Number of logical lines (0 for an empty file)."""
    if not text:
        return 0
    return len(text.splitlines())


def brace_pairs(text: str) -> Dict[int, int]:
    """Map each opening brace offset to its closing brace offset."""
    stack: List[int] = []
    pairs: Dict[int, int] = {}
    for index, char in enumerate(text):
        if char == "{":
            stack.append(index)
        elif char == "}" and stack:
            pairs[stack.pop()] = index
    return pairs


def depth_before(text: str) -> List[int]:
    """Brace depth immediately before each character offset."""
    depths = [0] * (len(text) + 1)
    depth = 0
    for index, char in enumerate(text):
        depths[index] = depth
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
    depths[len(text)] = depth
    return depths


def match_paren(text: str, open_index: int, limit: int | None = None) -> int:
    """Return the index of the paren matching text[open_index], or -1."""
    depth = 0
    end = len(text) if limit is None else min(limit, len(text))
    for index in range(open_index, end):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def find_body_brace(text: str, start: int, stop_chars: str = ";=") -> int:
    """Find the next opening brace before any stop character."""
    index = start
    while index < len(text):
        char = text[index]
        if char == "{":
            return index
        if char in stop_chars:
            return -1
        index += 1
    return -1


def mask_c_like(
    text: str,
    *,
    blank_strings: bool = True,
    rust: bool = False,
    backtick_strings: bool = True,
) -> str:
    """Mask comments (and optionally string literals), preserving length/newlines.

    This is deliberately lexical rather than semantic. It handles // and /* */
    comments (nested for Rust), quoted strings, Go raw backtick strings, Rust
    raw strings (r#"..."#), and Rust char literals vs. lifetimes.
    """
    out = list(text)
    n = len(text)
    i = 0

    def blank(start: int, end: int) -> None:
        if not blank_strings:
            return
        for pos in range(start, min(end, n)):
            if out[pos] not in "\r\n":
                out[pos] = " "

    while i < n:
        char = text[i]

        # Line comment.
        if char == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i + 2)
            if end < 0:
                end = n
            for pos in range(i, end):
                out[pos] = " "
            i = end
            continue

        # Block comment.
        if char == "/" and i + 1 < n and text[i + 1] == "*":
            if rust:
                depth = 1
                j = i + 2
                while j < n and depth > 0:
                    if text.startswith("/*", j):
                        depth += 1
                        j += 2
                    elif text.startswith("*/", j):
                        depth -= 1
                        j += 2
                    else:
                        j += 1
                end = j
            else:
                close = text.find("*/", i + 2)
                end = n if close < 0 else close + 2
            for pos in range(i, end):
                if out[pos] not in "\r\n":
                    out[pos] = " "
            i = end
            continue

        # Rust raw string: r"..." / r#"..."# / br#"..."#.
        if rust and (
            (char == "r")
            or (char == "b" and i + 1 < n and text[i + 1] == "r")
        ):
            j = i + (2 if char == "b" else 1)
            hashes = 0
            while j < n and text[j] == "#":
                hashes += 1
                j += 1
            if j < n and text[j] == '"':
                close_seq = '"' + ("#" * hashes)
                close = text.find(close_seq, j + 1)
                end = n if close < 0 else close + len(close_seq)
                blank(i, end)
                i = end
                continue

        # Apostrophes: only a real character literal ('a', '\n', '\x41') is
        # blanked. In C/C++, single quotes do not open strings, so C++14 digit
        # separators (1'000'000) and stray apostrophes outside literals are
        # ordinary characters. Treating them as the start of a string used to
        # blank everything up to the next apostrophe in the file, hiding the
        # braces, functions and calls in between. For Rust, lifetimes ('a)
        # still fail the literal check and are skipped as before.
        if char == "'":
            is_char = False
            end = i + 1
            if i + 2 < n and text[i + 1] != "\\" and text[i + 2] == "'":
                is_char = True
                end = i + 3
            elif i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and j < i + 14 and text[j] != "'":
                    j += 1
                if j < n and text[j] == "'":
                    is_char = True
                    end = j + 1
            if not is_char:
                i += 1
                continue
            blank(i, end)
            i = end
            continue

        # Ordinary string literal (and backtick raw strings where the language
        # has them, such as Go).
        if char == '"' or (backtick_strings and char == "`"):
            quote = char
            j = i + 1
            while j < n:
                if quote != "`" and text[j] == "\\":
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                j += 1
            end = min(j, n)
            blank(i, end)
            i = end
            continue

        i += 1

    return "".join(out)


def normalize_expr(expr: str) -> str:
    """Normalize a dotted/path call expression by removing whitespace."""
    return re.sub(r"\s+", "", expr).replace("?.", ".")
