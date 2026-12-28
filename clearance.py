"""Geometric screening for axis-aligned runs of circular pipe in millimetres."""
import json
import math


def _number(value):
    if type(value) not in (int, float) or not -1e10 <= value <= 1e10:
        raise ValueError("Expected finite numeric coordinates in millimetres")
    return float(value)


def _point(row):
    if not isinstance(row, list) or len(row) != 3:
        raise ValueError("Each point needs three coordinates in millimetres")
    return tuple(map(_number, row))


def _boxes(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 512:
        raise ValueError("Provide 1..512 obstacle boxes")
    for pair in raw:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Provide [min_xyz,max_xyz] for each obstacle")
        low, high = map(_point, pair)
        if any(a > b for a, b in zip(low, high)):
            raise ValueError("Obstacle minimum exceeds maximum")
        yield low, high


def check_route(points, obstacles, radius_mm, clearance_mm):
    """Minimum segment-to-box distance minus the radius of a swept sphere."""
    radius, required = _number(radius_mm), _number(clearance_mm)
    if radius <= 0 or required < 0:
        raise ValueError("Radius must be positive and clearance nonnegative")
    vertices = json.loads(points)
    if not isinstance(vertices, list) or not 2 <= len(vertices) <= 128:
        raise ValueError("Provide 2..128 centreline points")
    vertices = list(map(_point, vertices))
    boxes = list(_boxes(json.loads(obstacles)))
    worst = None
    violations = 0
    length = 0.0
    for i, (a, b) in enumerate(zip(vertices, vertices[1:]), 1):
        if sum(x != y for x, y in zip(a, b)) != 1:
            raise ValueError(f"Segment {i} must be nonzero and axis-aligned")
        length += math.dist(a, b)
        # For an orthogonal segment the three coordinate intervals form the
        # exact segment, so the Euclidean norm of interval gaps is exact.
        for j, (low, high) in enumerate(boxes, 1):
            gaps = [max(lo - max(x, y), min(x, y) - hi, 0.0)
                    for x, y, lo, hi in zip(a, b, low, high)]
            margin = math.hypot(*gaps) - (radius + required)
            violations += int(margin < 0)
            candidate = (margin, i, j)
            if worst is None or candidate < worst:
                worst = candidate
    margin, i, j = worst
    return json.dumps(dict(
        length_mm=length, min_margin_mm=margin, segment_1based=i, obstacle_1based=j,
        violations=violations, meets_requested_clearance=not violations,
        scope="Circular swept line versus supplied boxes only. Equality passes. "
              "Check fittings, self-intersections and applicable requirements separately."
    ), allow_nan=False)
