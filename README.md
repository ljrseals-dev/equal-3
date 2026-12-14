# Equation Solver + Telemetry Harness (v3)

Verifiable single-variable equation solver backed by SymPy, emitting a
Show-Your-Work object that conforms to a closed-rule v3 contract. Local
atel-style telemetry records paired tool events without ever injecting raw
logs into a model context.

## Quick start

```bash
python -m unittest discover -s tests -v
python app/server.py
# in another terminal:
curl -s -X POST http://localhost:8000/api/solve \
  -H 'Content-Type: application/json' \
  -d '{"equation":"x**2 - 5*x + 6 = 0"}' | python -m json.tool
```

## Contract summary

- **Closed rules only**: `add_both_sides`, `subtract_both_sides`,
  `multiply_both_sides`, `divide_both_sides`, `factor`, `expand`,
  `substitute`, `isolate_variable`, `apply_inverse_function`,
  `zero_product`, `square_both_sides`, `take_sqrt_both_sides`.
- **Non-preserving**: `square_both_sides`, `take_sqrt_both_sides`.
  Candidates they introduce are substituted into the original equation E0;
  failures go to `extraneous_roots`.
- **`verified=true`** only when candidate checks are complete, every accepted
  root passes E0, every extraneous root is listed, and no error occurred.
  Otherwise fail-closed.
- TI-84 programs are always labeled **UNTESTED ON HARDWARE**.
- Telemetry lives in `.atel/events.sqlite` (git-ignored).

## Layout

```
lib/solver.py              SymPy core + WorkedSolution + TI-BASIC
app/server.py              stdlib HTTP POST /api/solve
data/advanced_quadratics.jsonl
tests/                     exact symbolic + contract tests
atel/                      init, record, actions, timeline, CLI
docs/RESULTS_REPORT.md     honest verified vs AI-generated boundary
```

## Telemetry CLI

```bash
python -m atel.cli init
python -m atel.cli actions --search solve
python -m atel.cli timeline
```

## License

Original research harness. Fixtures are original generated content.
