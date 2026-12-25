"""Configuration loading for threaddesk.

Every entry point (CLI, API, workers) goes through :func:`parse_config` so
defaults, the JSON file and ``THREADDESK_*`` environment variables merge in
one predictable order.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

DEFAULTS: Dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8080,
    "database": "threaddesk.db",
    "debug": False,
}

ENV_PREFIX = "THREADDESK_"

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


class ConfigError(Exception):
    """Raised when a configuration file cannot be read or parsed."""


def load_env(prefix: str = ENV_PREFIX) -> Dict[str, Any]:
    """Collect ``THREADDESK_*`` environment overrides into a lower-case dict."""
    out: Dict[str, Any] = {}
    for key, value in os.environ.items():
        if not key.startswith(prefix):
            continue
        name = key[len(prefix):].lower()
        lowered = value.strip().lower()
        if lowered in _TRUE_VALUES:
            out[name] = True
        elif lowered in _FALSE_VALUES:
            out[name] = False
        else:
            out[name] = value
    return out


def merge_defaults(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    """Return a new mapping with ``overrides`` applied recursively on top of ``base``."""
    merged = dict(base)
    for key, value in overrides.items():
        current = merged.get(key)
        if isinstance(value, dict) and isinstance(current, dict):
            merged[key] = merge_defaults(current, value)
        else:
            merged[key] = value
    return merged


def _coerce_port(config: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a string port (usually from the environment) into an integer."""
    port = config.get("port")
    if isinstance(port, str) and port.isdigit():
        config["port"] = int(port)
    return config


def parse_config(path: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load a JSON config file, then apply defaults, env vars and explicit overrides.

    Precedence, lowest to highest: ``DEFAULTS``, the file at ``path``,
    ``THREADDESK_*`` environment variables, ``overrides``.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {path}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read config file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"config root in {path} must be a JSON object")
    merged = merge_defaults(DEFAULTS, raw)
    merged = merge_defaults(merged, load_env())
    if overrides:
        merged = merge_defaults(merged, overrides)
    return _coerce_port(merged)


def resolve_path(config: Dict[str, Any], key: str, base_dir: str = ".") -> str:
    """Resolve a filesystem setting from ``config`` against ``base_dir``."""
    value = str(config.get(key, ""))
    if not value:
        return ""
    if os.path.isabs(value):
        return value
    return os.path.normpath(os.path.join(base_dir, value))
