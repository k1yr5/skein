"""Command line entry point for threaddesk.

Usage examples::

    python cli.py create "Printer is offline" --owner mira
    python cli.py close 1
    python cli.py show 1
    python cli.py admin purge --token <token>
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, List, Optional

from auth import AuthError, verify_token
from config import ConfigError, parse_config, resolve_path
from db import connect, fetch_ticket
from handlers.admin import run_admin_command
from handlers.base import HandlerError
from handlers.export import run_export_command
from handlers.tickets import run_ticket_command


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser for the threaddesk CLI."""
    parser = argparse.ArgumentParser(prog="threaddesk", description="Small support-ticket service.")
    parser.add_argument("--config", default="threaddesk.json", help="Path to the JSON config file.")
    parser.add_argument("--actor", default="cli", help="Actor recorded in audit entries.")
    parser.add_argument("--token", default="", help="Bearer token for restricted commands.")
    sub = parser.add_subparsers(dest="command")

    create = sub.add_parser("create", help="Create a ticket.")
    create.add_argument("title")
    create.add_argument("--owner", default="")

    close = sub.add_parser("close", help="Close a ticket.")
    close.add_argument("id", type=int)

    show = sub.add_parser("show", help="Show one ticket as JSON.")
    show.add_argument("id", type=int)

    listing = sub.add_parser("list", help="List tickets.")
    listing.add_argument("--status", default=None)

    admin = sub.add_parser("admin", help="Run an admin action (issue, purge, list, audit).")
    admin.add_argument("action")
    admin.add_argument("--user", default="")
    admin.add_argument("--role", default="agent")

    export = sub.add_parser("export", help="Export tickets or audit rows as CSV.")
    export.add_argument("action", choices=["tickets", "audit"])

    sub.add_parser("whoami", help="Print the subject carried by --token.")
    return parser


def load_settings(args: argparse.Namespace) -> Dict[str, Any]:
    """Parse the config file and resolve the database path next to it."""
    settings = parse_config(args.config)
    base_dir = os.path.dirname(os.path.abspath(args.config))
    settings["database_path"] = resolve_path(settings, "database", base_dir)
    settings["config_dir"] = base_dir
    return settings


def build_payload(command: str, args: argparse.Namespace) -> Dict[str, Any]:
    """Translate parsed CLI arguments into the handler payload shape."""
    if command == "create":
        return {"title": args.title, "owner": args.owner}
    if command == "close":
        return {"id": args.id}
    if command == "show":
        return {"id": args.id}
    if command == "list":
        return {"status": args.status}
    if command == "admin":
        return {"action": args.action, "user": args.user, "role": args.role, "token": args.token}
    if command == "export":
        return {"action": args.action}
    return {}


def dispatch(
    conn: Any, settings: Dict[str, Any], command: str, payload: Dict[str, Any], actor: str
) -> Dict[str, Any]:
    """Route a command to the handler module that owns it."""
    if command in ("create", "close", "show", "list"):
        return run_ticket_command(conn, settings, command, payload, actor)
    if command == "admin":
        return run_admin_command(conn, settings, payload["action"], payload, actor)
    if command == "export":
        return run_export_command(conn, settings, payload["action"], payload, actor)
    raise SystemExit(f"unknown command: {command}")


def run_command(args: argparse.Namespace) -> int:
    """Execute one handler-backed command end to end and print its JSON result."""
    settings = load_settings(args)
    conn = connect(settings["database_path"])
    try:
        payload = build_payload(args.command, args)
        result = dispatch(conn, settings, args.command, payload, args.actor)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    finally:
        conn.close()


def show_ticket(args: argparse.Namespace) -> int:
    """Print one ticket by id without going through a handler."""
    settings = load_settings(args)
    conn = connect(settings["database_path"])
    try:
        ticket = fetch_ticket(conn, args.id)
    finally:
        conn.close()
    if ticket is None:
        print(f"ticket {args.id} not found")
        return 1
    print(json.dumps(ticket, indent=2, sort_keys=True))
    return 0


def whoami(args: argparse.Namespace) -> int:
    """Verify --token and print its subject and role."""
    try:
        claims = verify_token(args.token)
    except AuthError as exc:
        print(f"not authenticated: {exc}")
        return 1
    print(json.dumps({"sub": claims.get("sub"), "role": claims.get("role")}, sort_keys=True))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point: parse arguments and run the requested command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    try:
        if args.command == "show":
            return show_ticket(args)
        if args.command == "whoami":
            return whoami(args)
        return run_command(args)
    except (ConfigError, AuthError, HandlerError, OSError) as exc:
        print(f"error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
