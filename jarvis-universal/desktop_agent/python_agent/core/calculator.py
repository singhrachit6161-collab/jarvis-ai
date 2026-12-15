"""Safe arithmetic: parses the expression with `ast` and evaluates only numbers and arithmetic operators.
Never uses eval/exec. Small local models get arithmetic wrong, so numeric questions are computed here.
"""

from __future__ import annotations

import ast
import math
import operator as op
import re

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod, ast.Pow: op.pow}
_UN = {ast.UAdd: op.pos, ast.USub: op.neg}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round}

_WORDS = [
    (r"\bmultiplied\s+by\b|\btimes\b|\bguna\b|\binto\b|गुणा|×|\bx\b", "*"),
    (r"\bdivided\s+by\b|\bover\b|\bbhaag\b|भाग|÷", "/"),
    (r"\bplus\b|\bjod\b|\baur\b(?=\s*\d)|जमा|जोड़", "+"),
    (r"\bminus\b|\bghata\b|घटा", "-"),
    (r"\bto\s+the\s+power\s+of\b|\bpower\b|\^", "**"),
    (r"\bmod(?:ulo)?\b", "%"),
    (r"\bsquare\s+root\s+of\b", "sqrt "),
]
_LEAD = re.compile(r"^(?:what(?:'s|\s+is)|calculate|compute|solve|how\s+much\s+is|kitna\s+(?:hota\s+)?hai|"
                   r"kitna\s+hoga|batao)\s*", re.I)
_TRAIL = re.compile(r"\s*(?:kitna\s+(?:hota\s+)?hai|kitna\s+hoga|kya\s+hai|=|equals?)?\s*[?.!।]*$", re.I)
_EXPR = re.compile(r"^[\d\s.+\-*/%()]*(?:sqrt\s*\(?[\d\s.+\-*/%()]+\)?)?[\d\s.+\-*/%()]*$")
_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", re.I)


class CalcError(ValueError):
    pass


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
            raise CalcError("Exponent too large.")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        return _UN[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and len(node.args) == 1:
        return _FUNCS[node.func.id](_eval(node.args[0]))
    raise CalcError("Only numbers and + - * / % ** sqrt are allowed.")


def evaluate(expression: str) -> float | int:
    expr = expression.strip()
    if len(expr) > 200:
        raise CalcError("Expression too long.")
    expr = re.sub(r"sqrt\s+(\d+(?:\.\d+)?)", r"sqrt(\1)", expr)
    try:
        value = _eval(ast.parse(expr, mode="eval"))
    except ZeroDivisionError as e:
        raise CalcError("Division by zero.") from e
    except SyntaxError as e:
        raise CalcError("Not a valid arithmetic expression.") from e
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        value = int(value)
    return value


def to_expression(text: str) -> str | None:
    """Turn a spoken/typed arithmetic question into an expression, or None if it is not one."""
    t = text.strip().lower().replace(",", "")
    t = _LEAD.sub("", t)
    t = _TRAIL.sub("", t)
    t = _PCT.sub(r"(\1/100*\2)", t)
    for pat, rep in _WORDS:
        t = re.sub(pat, f" {rep} ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # "250 + 17%" means a 17% increase, not 250.17
    t = re.sub(r"(\d+(?:\.\d+)?)\s*([+-])\s*(\d+(?:\.\d+)?)\s*%(?!\s*\d)", r"(\1*(1\2\3/100))", t)
    if not t or not re.search(r"\d", t) or not re.search(r"[+\-*/%]|sqrt", t):
        return None
    if _EXPR.match(t):
        return t
    # Allow a few filler words around the maths ("yeh batao 45 * 3"), but no other numbers.
    m = re.search(r"(?:sqrt\s*)?[\d(][\d\s.+\-*/%()]*[\d)]", t)
    if not m or not re.search(r"[+\-*/%]|sqrt", m.group()):
        return None
    rest = (t[:m.start()] + " " + t[m.end():]).split()
    if len(rest) > 4 or any(re.search(r"\d", w) for w in rest):
        return None
    return m.group().strip() if _EXPR.match(m.group().strip()) else None


_EMBEDDED = re.compile(r"(?:what(?:'s|\s+is)|calculate|compute|solve)\s+(?P<e>[^:;]+?)\s*[?.!]*$", re.I)


def find_expression(text: str) -> str | None:
    """Like to_expression, but also finds 'what is 6 times 7' inside a longer sentence."""
    expr = to_expression(text)
    if expr is not None:
        return expr
    m = _EMBEDDED.search(text.strip())
    return to_expression(m["e"]) if m else None


def describe(expression: str) -> str:
    value = evaluate(expression)
    shown = f"{value:,.10g}" if isinstance(value, float) else f"{value:,}"
    return f"{expression.strip()} = {shown}"
