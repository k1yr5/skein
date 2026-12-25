"""Per-language source scanners. Every parser returns a JSON-serialisable fact."""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..model import detect_language
from .c import parse_c
from .docs import parse_doc
from .go import parse_go
from .js import parse_js
from .python import parse_python
from .rust import parse_rust


def parse_file(path: str, text: str, lang: Optional[str] = None) -> Dict[str, Any]:
    """Parse one file into a fact dict (nodes + raw references, no DB access)."""
    language = lang or detect_language(path)
    if language == "python":
        return parse_python(path, text)
    if language in ("javascript", "typescript"):
        return parse_js(path, text, language)
    if language == "go":
        return parse_go(path, text)
    if language == "rust":
        return parse_rust(path, text)
    if language in ("c", "cpp"):
        return parse_c(path, text, language)
    if language in ("markdown", "json", "yaml"):
        return parse_doc(path, text, language)
    raise ValueError(f"unsupported language for {path!r}: {language!r}")
