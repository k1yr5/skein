# threaddesk — the demo project used in `docs/SHOWCASE.md`

A small, real Python service (support tickets, signed-token auth, SQLite audit
log) kept deliberately tiny so every CLI output in the showcase fits on one
screen. It is not part of the skein package and is never imported by it.

```
threaddesk/
├── cli.py            # main() → parse_config → connect → handlers → db write
├── api.py            # in-process JSON API (imports auth, config, db, middleware)
├── middleware.py     # bearer-token extraction (imports auth)
├── config.py         # parse_config, load_env, merge_defaults, resolve_path
├── auth.py           # issue_token, verify_token, require_role, current_user
├── db.py             # connect, run_sql, write_audit, insert_ticket, update_status
├── models.py         # Ticket, AuditEvent
├── handlers/
│   ├── base.py       # BaseHandler (handle → validate → run → audit)
│   ├── tickets.py    # TicketHandler(BaseHandler), run_ticket_command
│   ├── admin.py      # AdminHandler(BaseHandler), imports auth, run_admin_command
│   ├── export.py     # ExportHandler(BaseHandler), run_export_command
│   └── __init__.py   # build_handlers, handler_for, command re-exports
└── threaddesk.json   # default config file
```

## Try it with skein

```bash
cd docs/demo/threaddesk
skein index .
skein callers parse_config
skein impact parse_config
skein path main run_sql
```

## Try it without skein

```bash
python -m py_compile *.py handlers/*.py
python cli.py create "Printer is offline" --owner mira
python cli.py list
```
