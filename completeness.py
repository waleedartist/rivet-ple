"""Spot work that was described or outlined instead of done. Conservative by design."""

import ast
import re

NUMBERED = re.compile(r"\s*#\s*\d+[.)]\s+\w")
MARKER = re.compile(r"#\s*(?:TODO|FIXME)\b|#.*\b(?:placeholder|not implemented|implement (?:this|here|later))\b",
                    re.IGNORECASE)
PROMISE = re.compile(
    r"\bto be (?:generated|implemented|completed|written|created) (?:by|in|once|later|next)\b"
    r"|\bwill (?:contain|be (?:generated|implemented|written|created|populated))\b"
    r"|\bnot yet (?:generated|implemented|written|created|complete)\b"
    r"|\binitial (?:script|file|code) (?:structure|skeleton|outline)\b"
    r"|\b(?:I|we) (?:still need to|will (?:now|next|then)) \w+",
    re.IGNORECASE,
)


def is_stub(node):
    if any("abstract" in ast.dump(d) or "overload" in ast.dump(d) for d in node.decorator_list):
        return False
    body = node.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    if not body:
        return True
    if len(body) > 1:
        return False
    only = body[0]
    if isinstance(only, ast.Raise):
        return only.exc is not None and "NotImplementedError" in ast.dump(only.exc)
    return isinstance(only, ast.Pass) or (
        isinstance(only, ast.Expr) and isinstance(only.value, ast.Constant) and only.value.value is ...
    )


def script_gaps(source):
    gaps = []
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return gaps  # the structural check reports this
    methods = {id(n) for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for n in c.body}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and is_stub(node):
            raises = any(isinstance(n, ast.Raise) for n in node.body)
            if id(node) not in methods or raises:  # empty methods are often valid hooks
                gaps.append(f"line {node.lineno}: function {node.name} has no implementation")
    steps, first = 0, 0
    for number, line in enumerate(source.splitlines() + ["end"], 1):
        if NUMBERED.match(line):
            first = first or number
            steps += 1
        elif line.strip() and not line.lstrip().startswith("#"):
            if steps >= 3:
                gaps.append(f"line {first}: {steps} numbered steps are comments with no code")
            steps = first = 0
        if MARKER.search(line):
            gaps.append(f"line {number}: {line.strip()[:100]}")
    return gaps[:8]


def message_gaps(text):
    return [f'final response says "{m[0]}"' for m in PROMISE.finditer(text or "")][:4]
