"""Bind a minimax-regret teaching scene to the existing calculation ASTs."""
import re

from qp_visual import Invalid, _label, _object, _require
from src.ruankao.qp_steps import _parse


def _axis(items, field):
    _require(isinstance(items, list) and 2 <= len(items) <= 8, field, 'COUNT')
    ids = []
    for item in items:
        _object(item, field, 'id label')
        _label(item['label'], field + '.label', 24)
        key = item['id']
        _require(isinstance(key, str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}', key), field + '.id', 'CELL')
        ids.append(key)
    _require(len(ids) == len(set(ids)), field, 'DUPLICATE_ID')
    return ids


def _scope(value, axis, ids=()):
    _require(isinstance(value, dict) and value.get('axis') == axis, 'scope', 'SCOPE')
    _object(value, 'scope', 'axis' if axis == 'row-maxima' else 'axis id')
    if axis != 'row-maxima':
        _require(value['id'] in ids, 'scope.id', 'CELL')
        return value['id']


def _name(ref):
    return ('name', ref)


def _difference(best, payoff, higher):
    a, b = _name(best), _name(payoff)
    return ('-', a, b) if higher else ('-', b, a)


def _extreme(tree, op, refs):
    return (tree[:2] == ('call', op) and len(tree[2]) == len(refs)
            and all(arg[0] == 'name' for arg in tree[2])
            and {arg[1] for arg in tree[2]} == set(refs))


def validate(scene, frames, block):
    _require(scene.get('direction') in ('higher-is-better', 'lower-is-better'), 'scene.direction', 'DIRECTION')
    _object(scene, 'scene', 'type direction unit rows columns cells reveal_step')
    _require(block['kind'] == 'method' and block['view'] == 'formula' and not block.get('qp_method_scope'),
             'qp_steps', 'UNSUPPORTED')
    rows, columns = _axis(scene['rows'], 'scene.rows'), _axis(scene['columns'], 'scene.columns')
    unit = scene['unit']
    if unit != '':
        _label(unit, 'scene.unit', 16)
    points = {f'{r}.{c}': (r, c) for r in rows for c in columns}
    inputs = {x['id']: x for x in block['inputs']}
    cells = scene['cells']
    _require(isinstance(cells, list) and len(cells) == len(points), 'scene.cells', 'COUNT')
    payoff_ids = {'payoff.' + point: pair for point, pair in points.items()}
    target_ids = {'regret.' + point: pair for point, pair in points.items()}
    payoffs, seen = {}, set()
    for cell in cells:
        _object(cell, 'scene.cells[]', 'id ref')
        key, ref = cell['id'], cell['ref']
        _require(isinstance(key, str) and key in payoff_ids, 'scene.cells[].id', 'CELL')
        _require(payoff_ids[key] not in payoffs, 'scene.cells[].id', 'DUPLICATE_ID')
        _require(isinstance(ref, str) and ref in inputs and ref not in seen, 'scene.cells[].ref', 'REF')
        _require(inputs[ref].get('unit', '') == unit, 'scene.unit', 'UNIT')
        payoffs[payoff_ids[key]] = ref
        seen.add(ref)
    _require(seen == inputs.keys(), 'scene.cells[].ref', 'REF')

    steps = block['steps']
    _require(len(steps) == len(columns) + len(points) + len(rows) + 1
             and len(frames) == len(steps) + len(columns), 'steps', 'COUNT')
    _require(scene['reveal_step'] == steps[-1]['id'], 'scene.reveal_step', 'REVEAL')
    higher = scene['direction'] == 'higher-is-better'
    best, regrets, worst = {}, {}, {}
    i = 0
    for step in steps:
        sid = step['id']
        try:
            _require(i < len(frames), 'steps', 'COUNT')
            frame = frames[i]
            i += 1
            _require(isinstance(frame, dict), 'steps[]')
            focus = None
            if frame.get('action') == 'focus-column':
                focus = frame
                _object(focus, 'steps[]', 'step action scope')
                _scope(focus['scope'], 'column', columns)
                _require(focus['step'] == sid and i < len(frames), 'focus.step', 'REF')
                frame = frames[i]
                i += 1
                _require(isinstance(frame, dict) and frame.get('action') == 'pick-extreme'
                         and frame.get('scope') == focus['scope'], 'scope', 'SCOPE')
            action = frame.get('action')
            _object(frame, 'steps[]', 'step action scope target' if action == 'diff-to-cell' else 'step action scope')
            _require(frame['step'] == sid, 'step', 'REF')
            _require(step.get('unit', '') == unit, 'step.unit', 'UNIT')
            _require(bool(step.get('expr')) and not step.get('verdicts') and not step.get('show'), 'step', 'EXPRESSION')
            tree, _ = _parse(step['expr'])
            if action == 'pick-extreme':
                col = _scope(frame['scope'], 'column', columns)
                _require(focus is not None and col not in best, 'scope', 'SCOPE')
                valid = _extreme(tree, 'max' if higher else 'min', [payoffs[r, col] for r in rows])
                best[col] = sid
            elif action == 'diff-to-cell':
                col = _scope(frame['scope'], 'column', columns)
                target = frame['target']
                _require(isinstance(target, str) and target in target_ids, 'target', 'CELL')
                pair = target_ids[target]
                _require(pair[1] == col and pair not in regrets, 'target', 'CELL')
                _require(col in best, 'scope', 'ORDER')
                valid = tree == _difference(best[col], payoffs[pair], higher)
                _require(valid or not any(tree == _difference(best[col], payoffs[r, col], higher) for r in rows),
                         'target', 'CELL')
                regrets[pair] = sid
            elif action == 'row-extreme':
                row = _scope(frame['scope'], 'row', rows)
                _require(row not in worst and all((row, c) in regrets for c in columns), 'scope', 'ORDER')
                valid = _extreme(tree, 'max', [regrets[row, c] for c in columns])
                worst[row] = sid
            elif action == 'pick-min-of-max':
                _scope(frame['scope'], 'row-maxima')
                _require(sid == scene['reveal_step'] and worst.keys() == set(rows), 'scene.reveal_step', 'REVEAL')
                valid = _extreme(tree, 'min', list(worst.values()))
            else:
                raise Invalid('action', 'ACTION')
            _require(valid, 'step.expr', 'EXPRESSION')
            _require(sid != scene['reveal_step'] or action == 'pick-min-of-max', 'scene.reveal_step', 'REVEAL')
        except Invalid as exc:
            exc.step = sid
            raise
    _require(i == len(frames), 'steps', 'COUNT')
