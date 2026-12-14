"""Exact two-variable trace projection. The viewport is not part of the LP."""
from fractions import Fraction as Q
from itertools import combinations
from math import isclose

from qp_visual import Invalid, _label, _object, _require
from qp_steps import evaluate, QPStepsError


def _intersection(p, q):
    a, b, r = p
    d, e, s = q
    det = a * e - d * b
    if not det:
        return None
    return Q(r * e - s * b, det), Q(a * s - d * r, det)


def _dot(coefficients, point):
    a, b, *_ = coefficients
    x, y = point
    return a * x + b * y


def _allows(lhs, op, rhs):
    return lhs >= rhs if op == '>=' else lhs <= rhs


def _geometry(lines, objective, sense):
    vertices = []
    seen = set()
    for (i, p), (j, q) in combinations(lines.items(), 2):
        cp, cq = p['coefficients'], q['coefficients']
        point = _intersection(cp, cq)
        if point is None:
            a, b, r = cp
            d, e, s = cq
            raise Invalid('constraints', 'PLANE_COINCIDENT' if a*s == d*r and b*s == e*r else 'PLANE_PARALLEL')
        # In a concurrent intersection, keep the first pair as the stable identity.
        if point in seen:
            continue
        seen.add(point)
        violations = []
        for key, line in lines.items():
            coeff = line['coefficients']
            lhs = _dot(coeff, point)
            if not _allows(lhs, line['op'], coeff[2]):
                violations.append({'id': key, 'lhs': str(lhs)})
        vertices.append(((i, j), point, violations, _dot(objective, point)))

    feasible = [v for v in vertices if not v[2]]
    # Nonnegative axes make the region pointed: a nonempty region must have a vertex.
    _require(feasible, 'constraints', 'PLANE_INFEASIBLE')
    # Every extreme ray of a nonzero pointed 2D recession cone is parallel to a boundary.
    rays = set()
    for line in lines.values():
        a, b, _ = line['coefficients']
        for ray in ((b, -a), (-b, a)):
            if all(_allows(_dot(l['coefficients'], ray), l['op'], 0) for l in lines.values()):
                rays.add(ray)
    sign = 1 if sense == 'min' else -1
    slopes = [sign * _dot(objective, ray) for ray in rays]
    if any(s < 0 for s in slopes):
        return vertices, bool(rays), None
    best = min(sign * v[3] for v in feasible)
    winners = [v[0] for v in feasible if sign * v[3] == best]
    _require(len(winners) == 1 and 0 not in slopes, 'objective', 'PLANE_TIED_OPTIMA')
    return vertices, bool(rays), winners[0]


def validate_plane(scene, steps, block):
    _require(isinstance(block, dict) and block.get('kind') == 'trace' and not block.get('choices')
             and not block.get('qp_method_scope'), 'qp_steps', 'PLANE_TRACE_ONLY')
    _object(scene, 'scene', 'type axes nonnegative constraints objective')
    _require(scene['nonnegative'] is True, 'nonnegative', 'PLANE_AXES_REQUIRED')
    axes = scene['axes']
    _require(isinstance(axes, list) and len(axes) == 2, 'axes')
    for label in axes:
        _label(label, 'axes', 32)
    try:
        results = evaluate(block)
    except QPStepsError as exc:
        raise Invalid('qp_steps', 'SOURCE') from exc
    inputs = {s['id']: s['example'] for s in block['inputs']}

    def coefficient(ref):
        val = inputs.get(ref) if isinstance(ref, str) else None
        _require(type(val) is int and abs(val) <= 10000, 'coefficient', 'PLANE_INPUT_REF')
        return val

    from qp_lesson import _ids
    lines = {}
    for key, line in _ids(scene['constraints'], 'constraints', 5).items():
        _object(line, 'constraint', 'id label a b rhs op')
        _require(key not in ('axisX', 'axisY'), 'constraints', 'DUPLICATE_ID')
        _label(line['label'], 'label', 32)
        a, b, rhs = [coefficient(line[field]) for field in ('a', 'b', 'rhs')]
        _require(a or b, 'constraint', 'PLANE_ZERO_NORMAL')
        _require(line['op'] in ('>=', '<='), 'op')
        lines[key] = {'label': line['label'], 'coefficients': [a, b, rhs], 'op': line['op']}
    lines.update(axisX={'label': '横坐标非负', 'coefficients': [1, 0, 0], 'op': '>='},
                 axisY={'label': '纵坐标非负', 'coefficients': [0, 1, 0], 'op': '>='})
    goal = scene['objective']
    _object(goal, 'objective', 'a b sense unit')
    a, b = (coefficient(goal[k]) for k in ('a', 'b'))
    sense = goal['sense']
    _require(sense in ('min', 'max'), 'sense')
    _label(goal['unit'], 'unit', 24)
    vertices, unbounded, winner = _geometry(lines, (a, b), sense)
    by_pair = {v[0]: v for v in vertices}
    wanted = {k for k, v in by_pair.items() if not v[2]}
    _require(isinstance(steps, list) and len(steps) == len(results), 'steps', 'COUNT')
    drawn, marked, compared = set(), set(), set()
    region = False
    for i, (step, result) in enumerate(zip(steps, results)):
        try:
            _require(isinstance(step, dict), 'step')
            action = step.get('action')
            _object(step, 'step', 'step action' if action in ('intersect-region', 'pick-optimum') else 'step action target')
            _require(step['step'] == result['id'], 'step', 'REF')
            target = step.get('target')
            if action == 'draw-constraint':
                _require(not region and isinstance(target, str) and target in lines and target not in drawn, 'target', 'PLANE_ORDER')
                drawn.add(target)
            elif action == 'intersect-region':
                _require(not region and drawn == lines.keys(), 'steps', 'PLANE_ORDER')
                region = True
            elif action in ('mark-vertex', 'evaluate-objective'):
                _require(region and isinstance(target, list) and len(target) == 2 and all(isinstance(k, str) for k in target), 'target', 'REF')
                pair = tuple(target)
                _require(pair in by_pair, 'target', 'REF')
                if action == 'mark-vertex':
                    _require(not compared and pair not in marked, 'steps', 'PLANE_ORDER')
                    marked.add(pair)
                else:
                    _require(marked == by_pair.keys() and pair in wanted and pair not in compared, 'steps', 'PLANE_ORDER')
                    value = result['value']
                    _require(value is not None and isclose(value, float(by_pair[pair][3]), rel_tol=1e-12, abs_tol=1e-9), 'objective', 'PLANE_VALUE')
                    _require(result.get('unit') == goal['unit'], 'objective', 'PLANE_UNIT')
                    compared.add(pair)
            else:
                _require(action == 'pick-optimum', 'action', 'ACTION')
                _require(i == len(results) - 1 and compared == wanted and result['value'] is None,
                         'steps', 'PLANE_ORDER')
        except Invalid as exc:
            exc.step = result['id']
            raise
    _require(steps[-1]['action'] == 'pick-optimum', 'steps', 'PLANE_ORDER')
    return dict(
        lines=[dict(line, id=key) for key, line in lines.items()],
        vertices=[dict(target=list(pair), point=list(map(float, point)), coordinates=list(map(str, point)),
                       violations=violations, objective_text=None if violations else str(cost))
                  for pair, point, violations, cost in vertices],
        objective=dict(sense=sense, unit=goal['unit'], coefficients=[a, b]),
        region_unbounded=unbounded,
        conclusion=dict({'tag': 'optimal', 'target': list(winner)} if winner else
                        {'tag': 'unbounded', 'code': 'PLANE_OBJECTIVE_UNBOUNDED'}, reveal_step=results[-1]['id']),
    )
