"""Dimensioned calculator. Parse a small arithmetic grammar, never evaluate Python."""

import ast
import json
import math
import operator
import re

import pint

UNITS = pint.UnitRegistry()
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}


def _value(node, inputs):
    if isinstance(node, ast.Name) and node.id in inputs:
        return inputs[node.id]
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        val = _value(node.operand, inputs)
        return -val if isinstance(node.op, ast.USub) else val
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = _value(node.left, inputs), _value(node.right, inputs)
        if isinstance(node.op, ast.Pow) and (type(b) is not float or abs(b) > 8):
            raise ValueError("Use numeric exponents between -8 and 8")
        return OPS[type(node.op)](a, b)
    raise ValueError("Expected names, numbers, parentheses or + - * / **")


def _unit(text):
    # No free-form expressions or arbitrary exponents in unit strings.
    atom = r"(?:[A-Za-z_µ°%]+|1)(?:(?:\^|\*\*)-?[0-8])?"
    if (
        not isinstance(text, str)
        or len(text) > 80
        or not re.fullmatch(rf"{atom}(?:[*/]{atom})*", text.replace(" ", ""))
    ):
        raise ValueError("Use simple units such as N, m^2, kN/m^2, degC, or dimensionless")
    return UNITS.parse_units(text)


def calculate(expression, inputs, target):
    """Inputs can be load=10 kip or a JSON map of names to [magnitude, unit]."""
    if inputs.lstrip().startswith("{"):
        values = json.loads(inputs)
    else:
        values = {}
        for item in re.split(r"[;,\n]", inputs):
            if not item.strip():
                continue
            name, _, raw = item.partition("=")
            key = name.strip()
            match = re.fullmatch(
                r"([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\s*(.*)", raw.strip()
            )
            if not match or key in values:
                raise ValueError("Use unique name=value unit inputs separated by semicolons")
            values[key] = [float(match[1]), match[2] or "dimensionless"]
    if not isinstance(values, dict) or len(values) > 40 or len(expression) > 512:
        raise ValueError("Expected a compact object of named inputs and a short formula")
    quantities = {}
    for key, pair in values.items():
        if not key.isidentifier() or not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Each variable needs a [number, unit] pair")
        number, unit = pair
        if type(number) not in (int, float) or not math.isfinite(number):
            raise ValueError("Use finite numeric inputs")
        quantities[key] = UNITS.Quantity(float(number), _unit(unit))
    result = _value(ast.parse(expression, mode="eval").body, quantities)
    if not isinstance(result, pint.Quantity):
        result = UNITS.Quantity(result)
    converted = result.to(_unit(target))
    if not math.isfinite(converted.magnitude):
        raise ValueError("Nonfinite result")
    return f"{expression} = {result:.12g} = {converted:.12g}"
