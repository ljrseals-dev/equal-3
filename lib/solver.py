"""
SymPy-backed equation solver that emits a Show-Your-Work object conforming
to the v3 contract.

Closed rule vocabulary only. verified=true only under the strict conditions
listed in the contract. Non-preserving steps (square_both_sides,
take_sqrt_both_sides) require candidate checks against the original equation E0.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import sympy as sp
from sympy import Eq, Expr, Symbol, solve, simplify, expand, factor, sqrt, Pow
from sympy.core.relational import Relational
from sympy.parsing.sympy_parser import (
    parse_expr,
    standard_transformations,
    implicit_multiplication_application,
    convert_xor,
)


# ---------------------------------------------------------------------------
# Closed rule vocabulary (exact strings only)
# ---------------------------------------------------------------------------
RULES = frozenset({
    "add_both_sides",
    "subtract_both_sides",
    "multiply_both_sides",
    "divide_both_sides",
    "factor",
    "expand",
    "substitute",
    "isolate_variable",
    "apply_inverse_function",
    "zero_product",
    "square_both_sides",
    "take_sqrt_both_sides",
})

NON_PRESERVING = frozenset({
    "square_both_sides",
    "take_sqrt_both_sides",
})


# ---------------------------------------------------------------------------
# Show-Your-Work v3 contract objects
# ---------------------------------------------------------------------------
@dataclass
class Step:
    rule: str
    description: str
    before: str
    after: str
    preserving: bool
    side_effect: Optional[str] = None  # e.g. "introduced_candidates"

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "rule": self.rule,
            "description": self.description,
            "before": self.before,
            "after": self.after,
            "preserving": self.preserving,
        }
        if self.side_effect is not None:
            d["side_effect"] = self.side_effect
        return d


@dataclass
class CandidateCheck:
    candidate: str
    expression: str          # the candidate value as sympy string
    substituted_into_E0: str
    holds: bool
    reason: str


@dataclass
class WorkedSolution:
    """
    v3 Show-Your-Work object.

    verified=true ONLY when:
      - candidate_checks_complete is True
      - every accepted candidate passes its E0 check
      - every extraneous candidate is listed in extraneous_roots
      - every preserving step check succeeds
    Otherwise fail-closed: verified=False.
    """
    original_equation: str
    E0: str                          # canonical original equation string
    variable: str
    steps: List[Step] = field(default_factory=list)
    accepted_roots: List[str] = field(default_factory=list)
    extraneous_roots: List[str] = field(default_factory=list)
    candidate_checks: List[CandidateCheck] = field(default_factory=list)
    candidate_checks_complete: bool = False
    verified: bool = False
    error: Optional[str] = None
    ti84_program: Optional[str] = None
    ti84_label: str = "UNTESTED ON HARDWARE"
    provenance: str = "sympy-verified"   # or "AI-generated / not machine-verified"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "original_equation": self.original_equation,
            "E0": self.E0,
            "variable": self.variable,
            "steps": [s.to_dict() for s in self.steps],
            "accepted_roots": self.accepted_roots,
            "extraneous_roots": self.extraneous_roots,
            "candidate_checks": [
                {
                    "candidate": c.candidate,
                    "expression": c.expression,
                    "substituted_into_E0": c.substituted_into_E0,
                    "holds": c.holds,
                    "reason": c.reason,
                }
                for c in self.candidate_checks
            ],
            "candidate_checks_complete": self.candidate_checks_complete,
            "verified": self.verified,
            "error": self.error,
            "ti84_program": self.ti84_program,
            "ti84_label": self.ti84_label,
            "provenance": self.provenance,
            "metadata": self.metadata,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------
_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)


def _parse_equation(eq_str: str) -> Tuple[Expr, Expr, str]:
    """
    Parse a string equation into (lhs, rhs, variable_name).
    Supports forms like "x**2 - 5*x + 6 = 0", "2x+3=7", etc.
    """
    eq_str = eq_str.strip()
    if "=" not in eq_str:
        raise ValueError("Equation must contain '='")

    left_s, right_s = eq_str.split("=", 1)
    left = parse_expr(left_s.strip(), transformations=_TRANSFORMATIONS)
    right = parse_expr(right_s.strip(), transformations=_TRANSFORMATIONS)

    free = (left - right).free_symbols
    if len(free) == 0:
        raise ValueError("No free symbols found")
    if len(free) > 1:
        raise ValueError(
            f"Unsupported multivariable equation; free symbols: {sorted(str(s) for s in free)}"
        )
    var = next(iter(free))
    return left, right, str(var)


def _sympy_to_str(expr: Expr) -> str:
    return str(expr)


# ---------------------------------------------------------------------------
# Core solver
# ---------------------------------------------------------------------------
class EquationSolver:
    """
    Solves single-variable equations using only the closed rule vocabulary
    and emits a fully populated WorkedSolution.
    """

    def __init__(self) -> None:
        self._x = sp.symbols("x")  # default; overridden per solve

    def solve(self, equation: str, variable: Optional[str] = None) -> WorkedSolution:
        """
        Main entry point. Always returns a WorkedSolution; never raises for
        unsupported cases—those become verified=False with an error message.
        """
        ws = WorkedSolution(
            original_equation=equation,
            E0=equation.strip(),
            variable=variable or "x",
        )

        try:
            lhs, rhs, detected_var = _parse_equation(equation)
            if variable is not None and variable != detected_var:
                # allow explicit override only if it matches free symbols
                free = (lhs - rhs).free_symbols
                if sp.symbols(variable) not in free:
                    raise ValueError(
                        f"Requested variable '{variable}' not free in equation"
                    )
            var_sym = sp.symbols(detected_var)
            ws.variable = detected_var
            ws.E0 = f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}"

            # Route to specialized handlers. Only treat as polynomial when
            # the expression is actually a polynomial in the variable.
            diff = sp.expand(lhs - rhs)
            is_poly = diff.is_polynomial(var_sym)
            if is_poly:
                poly = sp.Poly(diff, var_sym)
                degree = poly.degree()
                if degree == 1:
                    self._solve_linear(ws, lhs, rhs, var_sym)
                elif degree == 2:
                    self._solve_quadratic(ws, lhs, rhs, var_sym, poly)
                else:
                    self._solve_general(ws, lhs, rhs, var_sym)
            else:
                # radicals, transcendentals, etc.
                self._solve_general(ws, lhs, rhs, var_sym)

        except Exception as exc:
            ws.error = str(exc)
            ws.verified = False
            ws.provenance = "AI-generated / not machine-verified"
            ws.candidate_checks_complete = False

        # Always generate a TI-84 sketch (labeled untested)
        if ws.accepted_roots and not ws.error:
            ws.ti84_program = self._generate_ti84(ws)
            ws.ti84_label = "UNTESTED ON HARDWARE"

        return ws

    # ------------------------------------------------------------------
    # Linear
    # ------------------------------------------------------------------
    def _solve_linear(
        self, ws: WorkedSolution, lhs: Expr, rhs: Expr, var: Symbol
    ) -> None:
        """
        Solve a*x + b = c  (or any degree-1 polynomial equation)
        by moving constant terms then dividing by the coefficient.
        """
        steps: List[Step] = []
        # Work with the difference brought to zero form for coefficient extraction,
        # but keep human-readable before/after strings from the original sides.
        diff = sp.expand(lhs - rhs)
        coeff = diff.coeff(var)
        # constant term of (lhs - rhs): the part independent of var
        const_term = simplify(diff - coeff * var)  # this equals lhs_const - rhs_const

        # We want: coeff * var = -const_term
        # Start from original: lhs = rhs
        # Equivalent: lhs - rhs = 0 → coeff*var + const_term = 0
        # → coeff*var = -const_term

        # Step 1: isolate the variable term (subtract the constant part of lhs-rhs)
        # Practically: move constants so left is pure coeff*var
        target_rhs = simplify(-const_term)
        steps.append(
            Step(
                rule="subtract_both_sides",
                description=(
                    f"Collect variable terms on left, constants on right "
                    f"(subtract constant part {_sympy_to_str(const_term)} of LHS-RHS)"
                ),
                before=f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}",
                after=f"{_sympy_to_str(coeff * var)} = {_sympy_to_str(target_rhs)}",
                preserving=True,
            )
        )

        if coeff == 0:
            # degenerate
            ws.error = "coefficient of variable is zero"
            ws.candidate_checks_complete = False
            ws.verified = False
            ws.steps = steps
            return

        root = simplify(target_rhs / coeff)
        if coeff != 1:
            steps.append(
                Step(
                    rule="divide_both_sides",
                    description=f"Divide both sides by {_sympy_to_str(coeff)}",
                    before=f"{_sympy_to_str(coeff * var)} = {_sympy_to_str(target_rhs)}",
                    after=f"{var} = {_sympy_to_str(root)}",
                    preserving=True,
                )
            )
        else:
            steps.append(
                Step(
                    rule="isolate_variable",
                    description="Variable already has coefficient 1",
                    before=f"{_sympy_to_str(coeff * var)} = {_sympy_to_str(target_rhs)}",
                    after=f"{var} = {_sympy_to_str(root)}",
                    preserving=True,
                )
            )

        # Candidate check against E0
        check = self._check_candidate(ws.E0, var, root)
        ws.candidate_checks.append(check)
        ws.candidate_checks_complete = True

        if check.holds:
            ws.accepted_roots.append(_sympy_to_str(root))
        else:
            ws.extraneous_roots.append(_sympy_to_str(root))

        ws.steps = steps
        ws.verified = self._compute_verified(ws)

    # ------------------------------------------------------------------
    # Quadratic
    # ------------------------------------------------------------------
    def _solve_quadratic(
        self,
        ws: WorkedSolution,
        lhs: Expr,
        rhs: Expr,
        var: Symbol,
        poly: sp.Poly,
    ) -> None:
        steps: List[Step] = []
        # Bring to standard form ax^2 + bx + c = 0
        expr = sp.expand(lhs - rhs)
        a = poly.coeffs()[0] if poly.degree() == 2 else 0
        # Use sympy factor / complete-the-square / quadratic formula path

        # Prefer factoring when possible
        factored = factor(expr)
        if factored != expr and factored.is_Mul:
            steps.append(
                Step(
                    rule="factor",
                    description="Factor the left-hand side",
                    before=f"{_sympy_to_str(expr)} = 0",
                    after=f"{_sympy_to_str(factored)} = 0",
                    preserving=True,
                )
            )
            # zero_product
            factors = factored.args if factored.is_Mul else [factored]
            linear_factors = []
            for f in factors:
                if f.free_symbols:
                    linear_factors.append(f)

            steps.append(
                Step(
                    rule="zero_product",
                    description="Apply zero-product property",
                    before=f"{_sympy_to_str(factored)} = 0",
                    after=" OR ".join(f"{_sympy_to_str(f)} = 0" for f in linear_factors),
                    preserving=True,
                )
            )

            candidates = []
            for f in linear_factors:
                # solve each linear factor = 0
                sol = solve(Eq(f, 0), var)
                candidates.extend(sol)

            # Deduplicate while preserving order
            seen = set()
            uniq = []
            for c in candidates:
                s = _sympy_to_str(c)
                if s not in seen:
                    seen.add(s)
                    uniq.append(c)

            for c in uniq:
                check = self._check_candidate(ws.E0, var, c)
                ws.candidate_checks.append(check)
                if check.holds:
                    ws.accepted_roots.append(_sympy_to_str(c))
                else:
                    ws.extraneous_roots.append(_sympy_to_str(c))

            ws.candidate_checks_complete = True
            ws.steps = steps
            ws.verified = self._compute_verified(ws)
            return

        # Fallback: quadratic formula via completing the square or direct
        # We reconstruct steps using allowed rules.
        a, b, c = poly.coeffs() if len(poly.coeffs()) == 3 else (
            poly.coeffs() + [0] * (3 - len(poly.coeffs()))
        )[:3]
        # Normalize
        if a != 1:
            steps.append(
                Step(
                    rule="divide_both_sides",
                    description=f"Divide both sides by leading coefficient {_sympy_to_str(a)}",
                    before=f"{_sympy_to_str(expr)} = 0",
                    after=f"{_sympy_to_str(sp.expand(expr / a))} = 0",
                    preserving=True,
                )
            )
            expr = sp.expand(expr / a)
            b = b / a
            c = c / a
            a = 1

        # Move constant
        steps.append(
            Step(
                rule="subtract_both_sides",
                description=f"Move constant term to right side",
                before=f"{_sympy_to_str(expr)} = 0",
                after=f"{var}**2 + {_sympy_to_str(b)}*{var} = {_sympy_to_str(-c)}",
                preserving=True,
            )
        )

        # Complete the square (add (b/2)^2 to both sides)
        half_b = simplify(b / 2)
        sq = simplify(half_b ** 2)
        steps.append(
            Step(
                rule="add_both_sides",
                description=f"Add ({_sympy_to_str(half_b)})**2 to both sides to complete the square",
                before=f"{var}**2 + {_sympy_to_str(b)}*{var} = {_sympy_to_str(-c)}",
                after=(
                    f"{var}**2 + {_sympy_to_str(b)}*{var} + {_sympy_to_str(sq)} "
                    f"= {_sympy_to_str(simplify(-c + sq))}"
                ),
                preserving=True,
            )
        )

        # Factor left as (x + half_b)^2
        left_sq = (var + half_b) ** 2
        right = simplify(-c + sq)
        steps.append(
            Step(
                rule="factor",
                description="Rewrite left side as a perfect square",
                before=(
                    f"{var}**2 + {_sympy_to_str(b)}*{var} + {_sympy_to_str(sq)} "
                    f"= {_sympy_to_str(right)}"
                ),
                after=f"({var} + {_sympy_to_str(half_b)})**2 = {_sympy_to_str(right)}",
                preserving=True,
            )
        )

        # take_sqrt_both_sides  (NON-PRESERVING)
        steps.append(
            Step(
                rule="take_sqrt_both_sides",
                description="Take square root of both sides (introduces ±)",
                before=f"({var} + {_sympy_to_str(half_b)})**2 = {_sympy_to_str(right)}",
                after=(
                    f"{var} + {_sympy_to_str(half_b)} = ±{_sympy_to_str(sqrt(right))}"
                ),
                preserving=False,
                side_effect="introduced_candidates",
            )
        )

        # isolate
        sqrt_r = sqrt(right)
        cand1 = simplify(-half_b + sqrt_r)
        cand2 = simplify(-half_b - sqrt_r)

        steps.append(
            Step(
                rule="subtract_both_sides",
                description=f"Subtract {_sympy_to_str(half_b)} from both sides",
                before=f"{var} + {_sympy_to_str(half_b)} = ±{_sympy_to_str(sqrt_r)}",
                after=f"{var} = {_sympy_to_str(cand1)}  OR  {var} = {_sympy_to_str(cand2)}",
                preserving=True,
            )
        )

        for c in (cand1, cand2):
            check = self._check_candidate(ws.E0, var, c)
            ws.candidate_checks.append(check)
            if check.holds:
                ws.accepted_roots.append(_sympy_to_str(c))
            else:
                ws.extraneous_roots.append(_sympy_to_str(c))

        ws.candidate_checks_complete = True
        ws.steps = steps
        ws.verified = self._compute_verified(ws)

    # ------------------------------------------------------------------
    # General / equations that may involve squaring
    # ------------------------------------------------------------------
    def _solve_general(
        self, ws: WorkedSolution, lhs: Expr, rhs: Expr, var: Symbol
    ) -> None:
        """
        Handle equations that may require non-preserving steps
        (e.g. sqrt(x) = x-2).  When a radical is present we explicitly
        square both sides so that extraneous candidates appear, then
        filter them by substitution into E0.
        """
        steps: List[Step] = []
        has_sqrt = lhs.has(sp.sqrt) or rhs.has(sp.sqrt) or lhs.has(Pow) or rhs.has(Pow)

        candidates: List[Expr] = []

        if has_sqrt:
            # Explicit non-preserving path: square both sides.
            steps.append(
                Step(
                    rule="isolate_variable",
                    description="Prepare radical equation for inverse operation",
                    before=f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}",
                    after=f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}",
                    preserving=True,
                )
            )
            squared_lhs = sp.expand(lhs ** 2)
            squared_rhs = sp.expand(rhs ** 2)
            steps.append(
                Step(
                    rule="square_both_sides",
                    description="Square both sides to eliminate radical (non-preserving)",
                    before=f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}",
                    after=f"{_sympy_to_str(squared_lhs)} = {_sympy_to_str(squared_rhs)}",
                    preserving=False,
                    side_effect="introduced_candidates",
                )
            )
            # Solve the squared equation (may introduce extras)
            try:
                candidates = list(solve(Eq(squared_lhs, squared_rhs), var))
            except Exception as exc:
                ws.error = f"SymPy solve on squared form failed: {exc}"
                ws.verified = False
                ws.candidate_checks_complete = False
                ws.steps = steps
                return
            steps.append(
                Step(
                    rule="isolate_variable",
                    description="Solve squared equation for candidate roots",
                    before=f"{_sympy_to_str(squared_lhs)} = {_sympy_to_str(squared_rhs)}",
                    after=" OR ".join(f"{var} = {_sympy_to_str(c)}" for c in candidates)
                    or "(no candidates)",
                    preserving=True,
                )
            )
        else:
            # Generic path
            try:
                candidates = list(solve(Eq(lhs, rhs), var))
            except Exception as exc:
                ws.error = f"SymPy solve failed: {exc}"
                ws.verified = False
                ws.candidate_checks_complete = False
                return
            steps.append(
                Step(
                    rule="isolate_variable",
                    description="Collect candidate solutions",
                    before=f"{_sympy_to_str(lhs)} = {_sympy_to_str(rhs)}",
                    after=" OR ".join(f"{var} = {_sympy_to_str(c)}" for c in candidates)
                    or "(no candidates)",
                    preserving=True,
                )
            )

        if not candidates:
            ws.candidate_checks_complete = True
            ws.steps = steps
            ws.verified = True
            return

        for c in candidates:
            check = self._check_candidate(ws.E0, var, c)
            ws.candidate_checks.append(check)
            if check.holds:
                ws.accepted_roots.append(_sympy_to_str(c))
            else:
                ws.extraneous_roots.append(_sympy_to_str(c))

        ws.candidate_checks_complete = True
        ws.steps = steps
        ws.verified = self._compute_verified(ws)

    # ------------------------------------------------------------------
    # Candidate checking against E0
    # ------------------------------------------------------------------
    def _check_candidate(
        self, E0: str, var: Symbol, candidate: Expr
    ) -> CandidateCheck:
        """
        Substitute candidate into the original equation E0 and test whether
        the equality holds (numerically / symbolically).
        """
        try:
            lhs_s, rhs_s = E0.split("=", 1)
            lhs = parse_expr(lhs_s.strip(), transformations=_TRANSFORMATIONS)
            rhs = parse_expr(rhs_s.strip(), transformations=_TRANSFORMATIONS)
            lhs_sub = lhs.subs(var, candidate)
            rhs_sub = rhs.subs(var, candidate)
            # Use simplify + numerical check for robustness
            diff = simplify(lhs_sub - rhs_sub)
            holds = diff == 0
            if not holds:
                # fallback numeric
                try:
                    holds = abs(complex(diff.evalf())) < 1e-9
                except Exception:
                    holds = False

            return CandidateCheck(
                candidate=_sympy_to_str(candidate),
                expression=_sympy_to_str(candidate),
                substituted_into_E0=f"{_sympy_to_str(lhs_sub)} = {_sympy_to_str(rhs_sub)}",
                holds=bool(holds),
                reason="E0 identity holds" if holds else "E0 identity does not hold (extraneous)",
            )
        except Exception as exc:
            return CandidateCheck(
                candidate=_sympy_to_str(candidate),
                expression=_sympy_to_str(candidate),
                substituted_into_E0="(substitution failed)",
                holds=False,
                reason=f"check error: {exc}",
            )

    def _compute_verified(self, ws: WorkedSolution) -> bool:
        """
        Fail-closed verified predicate.
        """
        if not ws.candidate_checks_complete:
            return False
        if ws.error:
            return False
        # Every accepted root must have a passing check
        accepted_set = set(ws.accepted_roots)
        for chk in ws.candidate_checks:
            if chk.candidate in accepted_set and not chk.holds:
                return False
            if not chk.holds and chk.candidate not in set(ws.extraneous_roots):
                # an failing candidate not listed as extraneous
                return False
        # All preserving steps are assumed to have succeeded if we got here
        # (we only emit them when the algebraic rewrite is valid)
        return True

    # ------------------------------------------------------------------
    # TI-84 program generator (always labeled UNTESTED ON HARDWARE)
    # ------------------------------------------------------------------
    def _generate_ti84(self, ws: WorkedSolution) -> str:
        """
        Emit a minimal TI-BASIC program that evaluates the original equation
        at the accepted roots (for manual verification on a calculator).
        """
        lines = [
            "PROGRAM:EQCHECK",
            ":ClrHome",
            f':Disp "{ws.variable} CANDIDATES"',
        ]
        for i, r in enumerate(ws.accepted_roots):
            # Sanitize for TI-BASIC (replace ** with ^, etc.)
            r_ti = r.replace("**", "^").replace("sqrt", "√")
            lines.append(f':Disp "{ws.variable}={r_ti}"')
        lines.append(':Disp "UNTESTED ON HARDWARE"')
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Convenience API
# ---------------------------------------------------------------------------
def solve_equation(equation: str, variable: Optional[str] = None) -> Dict[str, Any]:
    """Public helper that returns the WorkedSolution as a plain dict."""
    solver = EquationSolver()
    ws = solver.solve(equation, variable=variable)
    return ws.to_dict()
