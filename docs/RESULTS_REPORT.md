# Results Report — Honest State

## Verified by SymPy (machine-checked)

- Typed single-variable equations solved with SymPy.
- Worked Solution object conforms to the v3 contract:
  - closed rule vocabulary only
  - preserving / non-preserving step flags
  - every candidate substituted into original equation E0
  - extraneous roots listed explicitly
- `verified=true` **only** when:
  1. `candidate_checks_complete` is true
  2. every accepted candidate passes its E0 check
  3. every failing candidate appears in `extraneous_roots`
  4. no error was raised during solving
- Otherwise the solver fails closed (`verified=false`).

## AI-generated / NOT machine-verified

- Any free-text chat, physics prose, theory, philosophy, or OCR-derived answer.
- These paths must never receive a fabricated `verified=true` flag.
- The solver marks parse / multivariable / unsupported failures with
  `provenance = "AI-generated / not machine-verified"`.

## Always UNTESTED ON HARDWARE

- TI-84 Plus CE TI-BASIC programs emitted by the solver.
- The field `ti84_label` is hard-coded to `"UNTESTED ON HARDWARE"`.

## Telemetry (atel)

- Local SQLite database at `.atel/events.sqlite`.
- Paired `started` / `finished` events via the `actions` context manager.
- Queryable by action name or free-text `--search` without dumping raw logs
  into a model context window.
- `.atel/` is git-ignored; recordings may contain prompts, intermediate code,
  or credentials and must be treated as sensitive.

## Corpus

- `data/advanced_quadratics.jsonl` supplies train / evaluation fixtures with
  provenance and license fields.
- Exact symbolic tests in `tests/` assert root sets, extraneous-root handling,
  fail-closed behaviour, and contract shape.

## What is intentionally minimal / not claimed

- Step-ledger reconstruction for arbitrary transcendental equations is heuristic;
  only linear, quadratic, and simple radical forms are fully exercised.
- No Anthropic (or any) chat API is embedded; `ANTHROPIC_API_KEY` stays
  server-side and optional.
- TI-BASIC is a sketch for manual calculator verification, never executed here.
