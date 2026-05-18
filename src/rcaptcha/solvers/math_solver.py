"""Math captcha solver.

Uses Python's ``ast`` module to parse and evaluate arithmetic expressions
extracted by ``MathCaptchaDetector``. We never use ``eval()``; instead we
walk the AST and only allow a small whitelist of nodes:

- ``Constant`` (numbers only)
- ``UnaryOp`` with ``UAdd`` / ``USub``
- ``BinOp`` with ``Add`` / ``Sub`` / ``Mult`` / ``Div`` / ``FloorDiv`` / ``Mod``
- ``Expression`` (root node)

Anything else (function calls, attribute access, names, imports) raises
``UnsafeExpressionError``.
"""

from __future__ import annotations

import ast
import time

from rcaptcha.core.errors import UnparseableCaptchaError, UnsafeExpressionError
from rcaptcha.core.types import CaptchaInfo, CaptchaType, SolvedCaptcha
from rcaptcha.solvers.base import BaseSolver, SolveContext

_ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Expression,
    ast.Constant,
    ast.UnaryOp,
    ast.UAdd,
    ast.USub,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Load,
)


def safe_eval_arithmetic(expression: str) -> int | float:
    """Safely evaluate a simple arithmetic expression.

    Raises:
        UnsafeExpressionError: if the AST contains anything not in the whitelist.
        UnparseableCaptchaError: if the expression is not valid Python at all.
    """
    # Normalize Indonesian / typographic operators
    normalized = (
        expression.replace("×", "*")
        .replace("x", "*")
        .replace("X", "*")
        .replace("−", "-")
        .replace("÷", "/")
    )

    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as e:
        raise UnparseableCaptchaError(f"Cannot parse expression {expression!r}: {e}") from e

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise UnsafeExpressionError(
                f"Disallowed AST node {type(node).__name__} in expression {expression!r}"
            )
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise UnsafeExpressionError(
                f"Only numeric constants are allowed, got {type(node.value).__name__}"
            )

    result = _eval_node(tree.body)
    return result


def _eval_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise UnsafeExpressionError(f"Non-numeric constant: {node.value!r}")
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise UnsafeExpressionError(f"Unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        op = node.op
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        if isinstance(op, ast.Div):
            if right == 0:
                raise UnparseableCaptchaError("Division by zero in math captcha")
            return left / right
        if isinstance(op, ast.FloorDiv):
            if right == 0:
                raise UnparseableCaptchaError("Division by zero in math captcha")
            return left // right
        if isinstance(op, ast.Mod):
            if right == 0:
                raise UnparseableCaptchaError("Modulo by zero in math captcha")
            return left % right
        raise UnsafeExpressionError(f"Unsupported binary op: {type(op).__name__}")
    raise UnsafeExpressionError(f"Unsupported AST node: {type(node).__name__}")


class MathSolver(BaseSolver):
    type = CaptchaType.MATH

    def solve(self, info: CaptchaInfo, ctx: SolveContext) -> SolvedCaptcha:
        start = time.monotonic()
        expression = info.metadata.get("expression")
        if not isinstance(expression, str) or not expression.strip():
            return SolvedCaptcha(
                info=info,
                success=False,
                reason="missing 'expression' in detector metadata",
                duration_ms=_elapsed_ms(start),
            )

        try:
            result = safe_eval_arithmetic(expression)
        except (UnsafeExpressionError, UnparseableCaptchaError) as e:
            return SolvedCaptcha(
                info=info,
                success=False,
                reason=str(e),
                duration_ms=_elapsed_ms(start),
            )

        # Render: prefer integer when result is whole.
        rendered = _format_result(result)

        if not ctx.dry_run:
            try:
                ctx.page.raw.fill(info.selector, rendered)
            except Exception as e:  # noqa: BLE001 — surface real reason
                return SolvedCaptcha(
                    info=info,
                    success=False,
                    value=rendered,
                    reason=f"failed to fill {info.selector!r}: {e}",
                    duration_ms=_elapsed_ms(start),
                )

        return SolvedCaptcha(
            info=info,
            success=True,
            value=rendered,
            duration_ms=_elapsed_ms(start),
        )


def _format_result(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
