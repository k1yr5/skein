# Skein sample repo

A tiny order-pricing pipeline spread across four languages, wired together so call-chain queries have something real to chew on.

## Pipelines

- **Python** — `py/app.py`: `main` -> `build_report` -> `price_order` -> `validate_order` -> `normalize_sku`
- **TypeScript** — `ts/src/index.ts`: `run` -> `welcome` -> `formatLabel`
- **Go** — `go/report.go`: `BuildReport` -> `Subtotal` (defined in `go/calc.go`)
- **Rust** — `rust/main.rs`: `main` -> `service::checkout` -> `Checkout::total` -> `Checkout::line_total` -> `add`

## Configuration

Runtime defaults live in [config.json](config.json) and [config.yaml](config.yaml).
