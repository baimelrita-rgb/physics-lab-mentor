"""A small, closed expression language for content (docs/21, section 4.2).

Station models and scenarios write formulas as data ("120.0 * frequency / poles - slip_rpm"). This is the
arithmetic subset of the CEL rules of docs/02: numbers, names, + - * / ** %, unary minus, comparisons,
`a if cond else b`, and a few functions. No attribute access, no calls other than the listed functions,
no loops: a content file can compute, never act.
"""
from __future__ import annotations

import ast
import math
import operator

FUNCS = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "round": round, "exp": math.exp, "log": math.log}
BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod}
CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
       ast.Eq: operator.eq, ast.NotEq: operator.ne}


class ExprError(ValueError):
    pass


def names(src: str | int | float) -> set[str]:
    """The variable names an expression uses (for content checks)."""
    if not isinstance(src, str):
        return set()
    tree = _parse(src)
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in FUNCS}


def _parse(src: str) -> ast.Expression:
    try:
        return ast.parse(src, mode="eval")
    except SyntaxError as e:
        raise ExprError(f"bad expression {src!r}: {e.msg}") from e


def evaluate(src: str | int | float, env: dict):
    """A number or a string literal stays as it is; a string is evaluated against `env`.
    A bare name that is not in env is returned as text (a level such as L1 is a value, not a variable)."""
    if not isinstance(src, str):
        return src
    tree = _parse(src)
    if isinstance(tree.body, ast.Name) and tree.body.id not in env:
        return src
    return _eval(tree.body, env, src)


def _eval(n: ast.AST, env: dict, src: str):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str)):
        return n.value
    if isinstance(n, ast.Name):
        if n.id not in env:
            raise ExprError(f"unknown name {n.id!r} in {src!r}")
        return env[n.id]
    if isinstance(n, ast.BinOp) and type(n.op) in BIN:
        return BIN[type(n.op)](_eval(n.left, env, src), _eval(n.right, env, src))
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        v = _eval(n.operand, env, src)
        return -v if isinstance(n.op, ast.USub) else v
    if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in CMP:
        return CMP[type(n.ops[0])](_eval(n.left, env, src), _eval(n.comparators[0], env, src))
    if isinstance(n, ast.IfExp):
        return _eval(n.body, env, src) if _eval(n.test, env, src) else _eval(n.orelse, env, src)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
        return FUNCS[n.func.id](*[_eval(a, env, src) for a in n.args])
    raise ExprError(f"not allowed in content expressions: {ast.dump(n)[:60]} in {src!r}")
