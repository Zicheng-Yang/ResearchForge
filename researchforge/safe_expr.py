"""Whitelist evaluator for arithmetic expressions on Pint quantities.

No call to eval, exec or compile is made. The expression is parsed into an AST and
only a small set of node types is interpreted.
"""
from __future__ import annotations

import ast
import math
from typing import Any

import numpy as np

MAX_LENGTH = 500
MAX_NODES = 200
MAX_EXPONENT = 12.0
# Resource limits: an expression is at most MAX_LENGTH characters and MAX_NODES syntax-tree nodes (which also bounds
# how deeply it can nest), every power has a constant exponent of at most MAX_EXPONENT, and a constant must fit a
# floating-point number. A malformed expression always raises UnsafeExpressionError, never TypeError or OverflowError.

_FUNCS = {
    "sqrt": np.sqrt,
    "abs": np.abs,
    "sin": np.sin,
    "cos": np.cos,
    "exp": np.exp,
    "log": np.log,
}
_CONSTANTS = {"pi": math.pi}


class UnsafeExpressionError(ValueError):
    """Raised when an expression uses anything outside the whitelist."""


def _parse(expr: str) -> ast.Expression:
    if not isinstance(expr, str):
        raise UnsafeExpressionError("expression must be text")
    if not expr.strip():
        raise UnsafeExpressionError("empty expression")
    if len(expr) > MAX_LENGTH:
        raise UnsafeExpressionError("expression too long")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:  # ValueError: for example a null byte
        raise UnsafeExpressionError(f"syntax error: {getattr(exc, 'msg', exc)}") from exc
    count = sum(1 for _ in ast.walk(tree))
    if count > MAX_NODES:
        raise UnsafeExpressionError("expression too complex")
    return tree


def free_symbols(expr: str) -> list[str]:
    """Names used by the expression, excluding whitelisted functions and constants. Validates the tree.

    Contract: names are returned in the order of their first appearance in the source text, each once.
    (The first QA snapshot got breadth-first tree order here; the interface was never meant to expose tree order.)
    """
    tree = _parse(expr)
    _validate(tree.body)
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in _FUNCS and n.id not in _CONSTANTS]
    names: list[str] = []
    for node in sorted(nodes, key=lambda n: (n.lineno, n.col_offset)):  # source order, not tree order
        if node.id not in names:
            names.append(node.id)
    return names


def _validate(node: ast.AST) -> None:
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            raise UnsafeExpressionError(f"operator {type(node.op).__name__} not allowed")
        _validate(node.left)
        _validate(node.right)
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.USub, ast.UAdd)):
            raise UnsafeExpressionError(f"operator {type(node.op).__name__} not allowed")
        _validate(node.operand)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise UnsafeExpressionError("only numeric constants are allowed")
        try:
            float(node.value)
        except OverflowError as exc:  # an integer literal with more digits than a float can hold
            raise UnsafeExpressionError("integer constant too large for a floating-point number") from exc
    elif isinstance(node, ast.Name):
        return
    elif isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            raise UnsafeExpressionError("function call not allowed")
        if node.keywords:
            raise UnsafeExpressionError("keyword arguments not allowed")
        if len(node.args) != 1:  # every whitelisted function takes exactly one argument
            raise UnsafeExpressionError(f"{node.func.id}() takes exactly one argument, {len(node.args)} given")
        for arg in node.args:
            _validate(arg)
    else:
        raise UnsafeExpressionError(f"{type(node).__name__} is not allowed")


def _const_number(node: ast.AST) -> float:
    """Evaluate a constant-only subtree (used for exponents)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _const_number(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _const_number(node.left), _const_number(node.right)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if b == 0:
            raise UnsafeExpressionError("division by zero in exponent")
        return a / b
    raise UnsafeExpressionError("exponent must be a constant number")


def _power(base, exponent: float):
    """base ** exponent on a number or a Pint quantity. The result must be a real number in float range."""
    try:
        value = base ** exponent
    except OverflowError as exc:
        raise UnsafeExpressionError("result too large for a floating-point number") from exc
    if isinstance(value, complex) or isinstance(getattr(value, "magnitude", None), complex):
        raise UnsafeExpressionError("a negative base with a fractional exponent has no real result")
    return value


def _eval(node: ast.AST, env: dict[str, Any]):
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise UnsafeExpressionError(f"unknown name '{node.id}'")
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, env)
        return -v if isinstance(node.op, ast.USub) else +v
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Pow):
            try:
                exp = _const_number(node.right)
            except OverflowError as exc:  # a product or quotient of literals that is too large for a float
                raise UnsafeExpressionError("exponent too large") from exc
            if not math.isfinite(exp) or abs(exp) > MAX_EXPONENT:
                raise UnsafeExpressionError("exponent too large")
            return _power(_eval(node.left, env), exp)
        a, b = _eval(node.left, env), _eval(node.right, env)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        return a / b
    if isinstance(node, ast.Call):
        func = _FUNCS[node.func.id]  # validated beforehand
        return func(*[_eval(a, env) for a in node.args])
    raise UnsafeExpressionError(f"{type(node).__name__} is not allowed")


def evaluate(expr: str, variables: dict[str, Any]):
    """Evaluate `expr` with `variables` (Pint quantities or numbers).

    Raises UnsafeExpressionError for anything outside the whitelist: disallowed syntax, unknown names, a wrong
    number of function arguments, constants or exponents beyond the limits, and results that are not real numbers
    in float range. pint.DimensionalityError is raised when units are inconsistent; ZeroDivisionError for a
    division by zero. A malformed expression never raises TypeError, OverflowError or AttributeError: those
    cases are reported as UnsafeExpressionError.
    """
    tree = _parse(expr)
    _validate(tree.body)
    with np.errstate(all="ignore"):  # an overflow or a division by zero gives inf or nan; the caller decides what that means
        return _eval(tree.body, variables)
