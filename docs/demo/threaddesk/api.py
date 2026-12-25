"""Tiny in-process JSON API for threaddesk.

There is no HTTP server here on purpose: the functions are simple request
handlers so the graph has a second entry point next to ``cli.py``.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from auth import AuthError, require_role, verify_token
from config import ConfigError, parse_config
from db import connect, fetch_ticket, insert_ticket, list_tickets
from handlers import build_handlers
from middleware import authenticate


def create_app(config_path: str) -> Dict[str, Any]:
    """Build the application state from a config file."""
    settings = parse_config(config_path)
    conn = connect(str(settings["database"]))
    return {"settings": settings, "conn": conn, "handlers": build_handlers(conn, settings)}


def close_app(app: Dict[str, Any]) -> None:
    """Close the database connection held by an app state."""
    app["conn"].close()


def handle_ticket_request(
    app: Dict[str, Any], method: str, headers: Dict[str, str], body: Dict[str, Any]
) -> Dict[str, Any]:
    """Handle ``/tickets`` CRUD requests with bearer-token authentication."""
    claims = authenticate(headers)
    role = str(claims.get("role", ""))
    if method == "GET":
        ticket_id = body.get("id")
        if ticket_id is not None:
            ticket = fetch_ticket(app["conn"], int(ticket_id))
            return {"status": 200 if ticket else 404, "body": ticket}
        return {"status": 200, "body": list_tickets(app["conn"], body.get("status"))}
    if method == "POST":
        if role not in ("agent", "admin"):
            return {"status": 403, "body": {"error": "agents and admins may create tickets"}}
        ticket_id = insert_ticket(app["conn"], body, str(claims.get("sub", "api")))
        return {"status": 201, "body": {"id": ticket_id}}
    return {"status": 405, "body": {"error": f"method {method} not allowed"}}


def handle_admin_request(
    app: Dict[str, Any], headers: Dict[str, str], body: Dict[str, Any]
) -> Dict[str, Any]:
    """Handle admin requests that need an admin token before dispatch."""
    claims = authenticate(headers)
    try:
        require_role(headers.get("Authorization", "").replace("Bearer ", ""), ("admin",))
    except AuthError as exc:
        return {"status": 403, "body": {"error": str(exc)}}
    action = str(body.get("action", ""))
    result = app["handlers"]["admin"].handle(action, body, str(claims.get("sub", "api")))
    return {"status": 200, "body": result}


def dispatch_json(app: Dict[str, Any], request: Dict[str, Any]) -> str:
    """Route a raw JSON request dict and return a JSON response string."""
    headers: Dict[str, str] = dict(request.get("headers") or {})
    body: Dict[str, Any] = dict(request.get("body") or {})
    path = str(request.get("path", "/tickets"))
    method = str(request.get("method", "GET")).upper()
    try:
        if path.startswith("/admin"):
            response = handle_admin_request(app, headers, body)
        else:
            response = handle_ticket_request(app, method, headers, body)
    except AuthError as exc:
        response = {"status": 401, "body": {"error": str(exc)}}
    return json.dumps(response, sort_keys=True)


def run_local(config_path: str, requests: Optional[list] = None) -> list:
    """Convenience helper: build an app, replay requests and close it."""
    app = create_app(config_path)
    try:
        return [dispatch_json(app, item) for item in (requests or [])]
    finally:
        close_app(app)
