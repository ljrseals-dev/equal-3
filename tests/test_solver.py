"""
Exact symbolic tests + contract validation for the v3 Show-Your-Work object.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import sympy as sp

from lib.solver import (
    RULES,
    NON_PRESERVING,
    EquationSolver,
    WorkedSolution,
    solve_equation,
)


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data" / "advanced_quadratics.jsonl"


class TestClosedVocabulary(unittest.TestCase):
    def test_rules_are_closed(self):
        expected = {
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
        }
        self.assertEqual(RULES, expected)

    def test_non_preserving_subset(self):
        self.assertEqual(
            NON_PRESERVING,
            {"square_both_sides", "take_sqrt_both_sides"},
        )


class TestPreservingQuadratic(unittest.TestCase):
    def test_factorable_quadratic_verified(self):
        r = solve_equation("x**2 - 5*x + 6 = 0")
        self.assertTrue(r["candidate_checks_complete"])
        self.assertTrue(r["verified"], msg=json.dumps(r, indent=2, default=str))
        roots = sorted(r["accepted_roots"], key=lambda s: sp.sympify(s))
        self.assertEqual([str(sp.sympify(x)) for x in roots], ["2", "3"])
        self.assertEqual(r["extraneous_roots"], [])
        # All steps must use closed vocabulary
        for step in r["steps"]:
            self.assertIn(step["rule"], RULES)
            if step["rule"] in NON_PRESERVING:
                self.assertFalse(step["preserving"])
            else:
                self.assertTrue(step["preserving"])

    def test_linear_preserving(self):
        r = solve_equation("3*x - 7 = 5")
        self.assertTrue(r["verified"])
        self.assertEqual(r["accepted_roots"], ["4"])
        self.assertTrue(all(s["preserving"] for s in r["steps"]))


class TestExtraneousRoot(unittest.TestCase):
    def test_sqrt_extraneous(self):
        """
        sqrt(x) = x - 2
        Squaring yields x = (x-2)**2 → x**2 - 5x + 4 = 0 → (x-1)(x-4)=0
        x=1 is extraneous; x=4 is valid.
        """
        r = solve_equation("sqrt(x) = x - 2")
        self.assertTrue(
            r["candidate_checks_complete"],
            msg="candidate checks must be complete",
        )
        # verified=true only if the spurious root is recorded as extraneous
        # and the accepted root passes E0
        accepted = {str(sp.sympify(a)) for a in r["accepted_roots"]}
        extraneous = {str(sp.sympify(e)) for e in r["extraneous_roots"]}
        self.assertIn("4", accepted)
        self.assertIn("1", extraneous)
        self.assertTrue(
            r["verified"],
            msg=(
                "verified must be true when extraneous root is listed and "
                "accepted root passes E0\n" + json.dumps(r, indent=2, default=str)
            ),
        )
        # Every candidate check that failed must appear in extraneous_roots
        for chk in r["candidate_checks"]:
            if not chk["holds"]:
                self.assertIn(
                    str(sp.sympify(chk["candidate"])),
                    extraneous,
                    msg=f"failing candidate {chk['candidate']} not listed as extraneous",
                )


class TestFailClosed(unittest.TestCase):
    def test_multivariable_fails_closed(self):
        r = solve_equation("x + y = 1")
        self.assertFalse(r["verified"])
        self.assertFalse(r["candidate_checks_complete"])
        self.assertIsNotNone(r["error"])
        self.assertIn("multivariable", r["error"].lower())

    def test_malformed_fails_closed(self):
        r = solve_equation("not an equation")
        self.assertFalse(r["verified"])
        self.assertFalse(r["candidate_checks_complete"])
        self.assertIsNotNone(r["error"])

    def test_no_equals_fails_closed(self):
        r = solve_equation("x**2 + 1")
        self.assertFalse(r["verified"])


class TestTI84(unittest.TestCase):
    def test_labeled_untested(self):
        r = solve_equation("x - 1 = 0")
        self.assertIsNotNone(r["ti84_program"])
        self.assertEqual(r["ti84_label"], "UNTESTED ON HARDWARE")
        self.assertIn("UNTESTED ON HARDWARE", r["ti84_program"])


class TestCorpusFixtures(unittest.TestCase):
    def test_fixtures_load_and_solve(self):
        self.assertTrue(FIXTURES.exists(), f"missing fixtures: {FIXTURES}")
        with FIXTURES.open() as f:
            lines = [json.loads(line) for line in f if line.strip()]
        self.assertGreaterEqual(len(lines), 5)
        solver = EquationSolver()
        for row in lines:
            eq = row["equation"]
            # Skip the sqrt case here; it is covered by TestExtraneousRoot
            if "sqrt" in eq:
                continue
            ws = solver.solve(eq)
            # Must not crash; verified may be true or false depending on form
            self.assertIsInstance(ws, WorkedSolution)
            self.assertEqual(ws.original_equation, eq)
            # Contract shape
            d = ws.to_dict()
            for key in (
                "original_equation",
                "E0",
                "variable",
                "steps",
                "accepted_roots",
                "extraneous_roots",
                "candidate_checks",
                "candidate_checks_complete",
                "verified",
                "ti84_label",
                "provenance",
            ):
                self.assertIn(key, d)


class TestProvenanceBoundary(unittest.TestCase):
    def test_sympy_path_is_verified_provenance(self):
        r = solve_equation("x**2 - 1 = 0")
        self.assertEqual(r["provenance"], "sympy-verified")
        self.assertTrue(r["verified"])

    def test_error_path_is_not_machine_verified(self):
        r = solve_equation("x + y = 0")
        self.assertIn("not machine-verified", r["provenance"])
        self.assertFalse(r["verified"])


if __name__ == "__main__":
    unittest.main()
