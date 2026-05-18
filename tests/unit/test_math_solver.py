"""Tests for the safe AST math evaluator and MathSolver."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rcaptcha.core.errors import UnparseableCaptchaError, UnsafeExpressionError
from rcaptcha.core.types import CaptchaInfo, CaptchaType
from rcaptcha.solvers.math_solver import (
    MathSolver,
    safe_eval_arithmetic,
)

# ---------- safe_eval_arithmetic ----------


@pytest.mark.parametrize(
    "expr,expected",
    [
        ("7 + 8", 15),
        ("12 - 5", 7),
        ("4 * 3", 12),
        ("4 x 3", 12),
        ("4 × 3", 12),
        ("10 / 4", 2.5),
        ("9 − 3", 6),
        ("-5 + 10", 5),
        ("2 * -3", -6),
        ("100 % 7", 2),
        ("17 // 5", 3),
    ],
)
def test_safe_eval_arithmetic_ok(expr: str, expected: int | float) -> None:
    assert safe_eval_arithmetic(expr) == expected


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('rm -rf /')",
        "open('/etc/passwd').read()",
        "print(1)",
        "abs(-1)",
        "lambda y: y",
        "2 ** 100",  # power not whitelisted
        "[1,2,3]",
        "{1: 2}",
        "True and False",  # boolean op
        "1 == 1",  # comparison
        "'a' + 'b'",  # string constants
    ],
)
def test_safe_eval_arithmetic_rejects_unsafe(expr: str) -> None:
    with pytest.raises(UnsafeExpressionError):
        safe_eval_arithmetic(expr)


@pytest.mark.parametrize(
    "expr",
    [
        # 'x' gets normalized to '*' (multiplication), so a bare 'x'
        # becomes invalid Python — equally rejected, just via a different path.
        "y + 1",  # bare name
    ],
)
def test_safe_eval_arithmetic_rejects_bare_names(expr: str) -> None:
    with pytest.raises(UnsafeExpressionError):
        safe_eval_arithmetic(expr)


@pytest.mark.parametrize("expr", ["7 +", "*", "7 7", "(", ""])
def test_safe_eval_arithmetic_unparseable(expr: str) -> None:
    with pytest.raises(UnparseableCaptchaError):
        safe_eval_arithmetic(expr)


def test_safe_eval_arithmetic_division_by_zero() -> None:
    with pytest.raises(UnparseableCaptchaError):
        safe_eval_arithmetic("5 / 0")


@given(
    a=st.integers(min_value=-1000, max_value=1000),
    b=st.integers(min_value=-1000, max_value=1000),
    op=st.sampled_from(["+", "-", "*"]),
)
@settings(max_examples=100, deadline=None)
def test_property_arithmetic_matches_python(a: int, b: int, op: str) -> None:
    """Whatever rcaptcha computes must equal Python's own arithmetic."""
    expected = {"+": a + b, "-": a - b, "*": a * b}[op]
    assert safe_eval_arithmetic(f"{a} {op} {b}") == expected


# ---------- MathSolver dry-run ----------


class _FakeCtx:
    """Minimal stand-in for SolveContext so we can test dry-run paths
    without spinning up a Playwright browser."""

    def __init__(self) -> None:
        self.dry_run = True
        self.page = None
        self.config = None


def test_math_solver_dry_run_returns_value() -> None:
    info = CaptchaInfo(
        type=CaptchaType.MATH,
        selector="#captcha",
        metadata={"expression": "7 + 8"},
    )
    solver = MathSolver()
    result = solver.solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success is True
    assert result.value == "15"


def test_math_solver_handles_missing_expression() -> None:
    info = CaptchaInfo(type=CaptchaType.MATH, selector="#captcha", metadata={})
    solver = MathSolver()
    result = solver.solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success is False
    assert "missing" in (result.reason or "").lower()


def test_math_solver_reports_unsafe_expression() -> None:
    info = CaptchaInfo(
        type=CaptchaType.MATH,
        selector="#captcha",
        metadata={"expression": "__import__('os').system('id')"},
    )
    solver = MathSolver()
    result = solver.solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success is False
    assert "Disallowed" in (result.reason or "")


def test_math_solver_formats_integer_result_without_dot() -> None:
    info = CaptchaInfo(
        type=CaptchaType.MATH,
        selector="#captcha",
        metadata={"expression": "10 / 5"},
    )
    solver = MathSolver()
    result = solver.solve(info, _FakeCtx())  # type: ignore[arg-type]
    assert result.success is True
    assert result.value == "2"
