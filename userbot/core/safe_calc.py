"""A safe arithmetic evaluator built on :mod:`ast` (no ``eval``)."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any, cast

__all__ = ["CalcError", "evaluate"]

_BINARY: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "factorial": math.factorial,
}
_CONSTANTS = {"pi": math.pi, "e": math.e, "tau": math.tau}
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫×÷", "0123456789.*/")
MAX_LENGTH = 200
MAX_POWER = 1000
MAX_FACTORIAL = 500
MAX_MAGNITUDE = 1e300


class CalcError(ValueError):
    """The expression is invalid or unsafe."""


def evaluate(expression: str) -> float | int:
    """Evaluate numbers, + - * / // % ** (bounded), parentheses, constants and a few math functions.

    Raises:
        CalcError: Syntax errors, unsupported constructs, huge numbers or math errors.
    """
    text = expression.translate(_DIGITS).replace("^", "**").strip()
    if not text or len(text) > MAX_LENGTH:
        raise CalcError("expression is empty or too long")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as error:
        raise CalcError("invalid expression") from error
    try:
        result = _eval(tree.body)
    except (ArithmeticError, ValueError, TypeError) as error:
        raise CalcError(str(error) or type(error).__name__) from error
    if isinstance(result, float) and (math.isnan(result) or abs(result) > MAX_MAGNITUDE):
        raise CalcError("result out of range")
    if isinstance(result, int) and result.bit_length() > 3000:
        raise CalcError("result out of range")
    return cast("float | int", result)


def _eval(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_POWER or abs(left) > MAX_MAGNITUDE ** (1 / 4)):
            raise CalcError("exponent too large")
        return _BINARY[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
        and len(node.args) <= 2
    ):
        args = [_eval(arg) for arg in node.args]
        if node.func.id == "factorial" and (not args or args[0] > MAX_FACTORIAL):
            raise CalcError("factorial argument too large")
        return _FUNCTIONS[node.func.id](*args)
    raise CalcError("unsupported expression")
