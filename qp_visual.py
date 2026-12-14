"""qp-visual-v1 wire checks for a validated qp_steps block (no overlays)."""
import hashlib
import json
import re

MAX_BYTES = 8192
MAX_STEPS = 80


class CheckedDict(dict):
    """Retain duplicate evidence without aborting JSON import for other cards."""
    def __init__(self, pairs):
        super().__init__(pairs)
        self.duplicate = len(self) != len(pairs)


def checked_pairs(pairs):
    # Keep ordinary content as plain dicts (including during deep copy).
    obj = dict(pairs)
    return obj if len(obj) == len(pairs) else CheckedDict(pairs)


def _compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def basis_hash(block):
    return hashlib.sha256(b'qp-visual-v1\n' + _compact(block)).hexdigest()


class Invalid(ValueError):
    step = None


def _require(ok, field, code='SCHEMA'):
    if not ok:
        raise Invalid(field, code)


def _object(obj, field, keys):
    _require(isinstance(obj, dict), field)
    _require(not getattr(obj, 'duplicate', False), field, 'DUPLICATE_KEY')
    _require(obj.keys() == set(keys.split()), field, 'FIELDS')


def _label(value, field, limit=32):
    _require(isinstance(value, str) and value.strip() and len(value) <= limit
             and value.isprintable() and not re.search(r'[<>{}]', value), field, 'TEXT')


def _bars(scene, steps, block):
    import qp_steps
    partial = scene.get('partial') is True
    _object(scene, 'scene', 'type bars unit partial' if partial else 'type bars unit')
    inputs = {x['id']: x for x in block['inputs']}
    bars, unit = scene['bars'], scene['unit']
    _require(isinstance(bars, list) and all(isinstance(r, str) and r in inputs for r in bars)
             and len(set(bars)) == len(bars) and (partial or len(bars) == len(inputs)), 'scene.bars', 'REF')
    if unit != '':
        _label(unit, 'scene.unit', 16)
    _require(all(inputs[r].get('unit', '') == unit for r in bars), 'scene.unit', 'UNIT')
    _require(partial or len(steps) == len(block['steps']), 'steps', 'COUNT')
    remaining = iter(block['steps'])
    used = set()
    for frame in steps:
        _object(frame, 'steps[]', 'step action base other end')
        step = next((s for s in remaining if s['id'] == frame['step']), None)
        if step is None:
            raise Invalid('step', 'REF')
        try:
            for role in ('base', 'other', 'end'):
                _object(frame[role], role, 'ref')
            _require(frame['step'] == frame['end']['ref'] == step['id'], 'end.ref', 'REF')
            a, b = frame['base']['ref'], frame['other']['ref']
            _require(a in bars and b in bars and a != b, 'base/other', 'REF')
            used.update((a, b))
            _require(frame['action'] in ('compare', 'ratio'), 'action', 'ACTION')
            ratio = frame['action'] == 'ratio'
            _require(not ratio or block.get('qp_method_scope') == {'type': 'independent-comparisons'}, 'action', 'SCOPE')
            _require(step.get('unit', '') == ('' if ratio else unit), 'end.unit', 'UNIT')
            _require(bool(step.get('expr')), 'step', 'EXPRESSION')
            tree, _ = qp_steps._parse(step['expr'])
            _require(tree == ('/' if ratio else '-', ('name', a), ('name', b)), 'step', 'EXPRESSION')
        except Invalid as exc:
            exc.step = step['id']
            raise
    _require(not partial or used == set(bars), 'scene.bars', 'REF')


def _validate(v, block):
    import qp_steps
    _object(v, 'qp_visual', 'version basis_hash scene steps')
    _require(len(_compact(v)) <= MAX_BYTES, 'qp_visual', 'SIZE')
    _require(type(v['version']) is int and v['version'] == 1, 'version', 'VERSION')
    scope = block.get('qp_method_scope')
    _require(not block.get('choices'), 'qp_steps', 'UNSUPPORTED')
    _require(v['basis_hash'] == basis_hash(block), 'basis_hash', 'STALE')
    steps, scene = v['steps'], v['scene']
    if isinstance(scene, dict) and scene.get('type') == 'matrix':
        from qp_matrix import validate
        _require(isinstance(steps, list) and 0 < len(steps) <= MAX_STEPS, 'steps', 'COUNT')
        return validate(scene, steps, block)
    _require(isinstance(steps, list) and 0 < len(steps) <= min(MAX_STEPS, len(block['steps'])), 'steps', 'COUNT')
    if isinstance(scene, dict) and scene.get('type') == 'bars':
        _require(block['kind'] == 'method' and block['view'] == 'formula', 'qp_steps', 'UNSUPPORTED')
        return _bars(scene, steps, block)
    _require(block['kind'] == 'trace' or (scope and scope['type'] == 'cashflow-first-crossing'),
             'qp_steps', 'UNSUPPORTED')
    if scope:
        _require(len(steps) == len(scope['balances']), 'steps', 'COUNT')
    _object(scene, 'scene', 'type periods rows unit')
    _require(scene['type'] == 'cashflow', 'scene.type', 'SCENE')
    rows, periods = scene['rows'], scene['periods']
    _require(isinstance(rows, list) and len(rows) == 2, 'scene.rows')
    _require(isinstance(periods, list) and len(periods) == len(steps) + 1, 'scene.periods')
    for items, key in ((rows, 'rows'), (periods, 'periods')):
        for item in items:
            _object(item, key, 'id label')
            _label(item['label'], key + '.label')
            _require(isinstance(item['id'], str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}', item['id']), key + '.id')
        _require(len({i['id'] for i in items}) == len(items), key, 'DUPLICATE_ID')
    _require({r['id'] for r in rows} == {'flow', 'balance'}, 'scene.rows')
    if scene['unit'] != '':
        _label(scene['unit'], 'scene.unit', 16)

    specs = {x['id']: x for x in block['inputs']}
    positions = {x['id']: i for i, x in enumerate(block['steps'])}
    specs.update({x['id']: x for x in block['steps']})
    previous, units = None, set()
    for i, step in enumerate(steps):
        try:
            _object(step, 'steps[]', 'step action start change end hint')
            sid = step['step']
            _require(isinstance(sid, str) and sid in positions, 'step', 'REF')
            _require(step['action'] == 'accumulate', 'action', 'ACTION')
            hint = step['hint']
            _require(isinstance(hint, str) and len(hint) <= 160, 'hint')
            _label(re.sub(r'\{(?:start|change|end)\}', 'X', hint), 'hint', 160)
            _require(not re.search(r'\d', hint), 'hint', 'LITERAL')
            for role, col, row in (('start', i, 'balance'), ('change', i+1, 'flow'), ('end', i+1, 'balance')):
                part = step[role]
                _object(part, role, 'ref cell label')
                _label(part['label'], role + '.label')
                _require(part['cell'] == periods[col]['id'] + '.' + row, role + '.cell', 'CELL')
                ref = part['ref']
                _require(isinstance(ref, str) and ref in specs and
                         (ref == sid if role == 'end' else positions.get(ref, -1) < positions[sid]), role + '.ref', 'REF')
                if specs[ref].get('unit'):
                    units.add(specs[ref]['unit'])
            _require(len(units) <= 1 and (not scene['unit'] or scene['unit'] in units), 'scene.unit', 'UNIT')
            a, b = step['start']['ref'], step['change']['ref']
            if scope:
                _require((a, b, sid) == (previous or scope['initial'], scope['flows'][i], scope['balances'][i]),
                         'step', 'SCOPE')
            _require(a != b and (previous is None or a == previous), 'start.ref', 'CHAIN')
            _require(bool(specs[sid].get('expr')), 'step', 'EXPRESSION')
            tree, _ = qp_steps._parse(specs[sid]['expr'])
            start, change = ('name', a), ('name', b)
            # A positive initial cost can be subtracted from the first flow.
            _require(tree in (('+', start, change), ('+', change, start), ('-', start, change))
                     or (i == 0 and tree == ('-', change, start)), 'step', 'EXPRESSION')
            previous = sid
        except Invalid as exc:
            exc.step = step.get('step') if isinstance(step, dict) else None
            raise


def _author(method, generated_at, inputs, steps, scope, scene, actions):
    import qp_steps
    block = dict(schema='qp-steps-v1', method=method['title'], kind='method', view='formula',
                 inputs=inputs, steps=steps,
                 provenance=dict(generator='skill', generated_at=generated_at,
                                 source_questions=method.get('question_ids', []) + method.get('sub_question_ids', []),
                                 basis_hash=qp_steps.basis_hash(method['title'], method['formula'])))
    if scope:
        block['qp_method_scope'] = scope
    return dict(qp_steps=block, qp_visual=dict(version=1, basis_hash=basis_hash(block), scene=scene, steps=actions))


def minimax_regret(method, *, rows, columns, values, direction, source, generated_at, unit=''):
    """Bind demand columns to alternatives. Only the player names winners."""
    from qp_matrix import _axis
    import qp_steps
    row_ids = _axis(rows, 'rows')
    col_ids = _axis(columns, 'columns')
    _label(source, 'source', 100)
    _require(direction in ('higher-is-better', 'lower-is-better'), 'direction', 'DIRECTION')
    _require(isinstance(values, list) and len(values) == len(rows) and all(
        isinstance(row, list) and len(row) == len(columns) for row in values), 'values', 'COUNT')
    higher = direction == 'higher-is-better'
    op, extreme, metric = ('max', '最高', '收益') if higher else ('min', '最低', '成本')
    difference = '同列最高收益减本格收益' if higher else '本格成本减同列最低成本'
    formula = f'按需求列取{extreme}{metric}；{difference}，填后悔值；逐行取最大后悔值，再取其中最小。'
    inputs, steps, cells, actions = [], [], [], []

    def step(sid, title, expr, explain, action, scope, **extra):
        steps.append(dict(id=sid, title=title, expr=expr, explain=explain, unit=unit, digits=2))
        actions.append(dict(step=sid, action=action, scope=scope, **extra))

    for j, col in enumerate(col_ids):
        scope = dict(axis='column', id=col)
        sid = f'best{j}'
        actions.append(dict(step=sid, action='focus-column', scope=scope))
        refs = ','.join(f'x{i}{j}' for i in range(len(rows)))
        why = f'只在同一种需求下比{metric}'
        step(sid, f"需求{columns[j]['label']}：列{extreme}", f'{op}({refs})',
             source + why + '。' if j == 0 else why + '，不能横跨状态。', 'pick-extreme', scope)
    for i, row in enumerate(row_ids):
        label = rows[i]['label']
        regrets = []
        for j, col in enumerate(col_ids):
            demand = columns[j]['label']
            ref, point = f'x{i}{j}', f'{row}.{col}'
            inputs.append(dict(id=ref, label=f'来源：{label} 行需求{demand}{metric}', example=values[i][j], unit=unit))
            cells.append(dict(id='payoff.' + point, ref=ref))
            regrets.append(f'r{i}{j}')
            step(regrets[-1], f'{label} × {demand}：填后悔格', f'best{j}-{ref}' if higher else f'{ref}-best{j}',
                 f'用需求{demand}列最高收益减{label}行该格收益；负收益也按原符号减。' if higher else
                 f'用{label}行该格成本减需求{demand}列最低成本。', 'diff-to-cell',
                 dict(axis='column', id=col), target='regret.' + point)
        step(f'w{i}', label + '：最坏损失', 'max(' + ','.join(regrets) + ')', '在该行选最大的机会损失。',
             'row-extreme', dict(axis='row', id=row))
    step('least', '行最大值中取最小', 'min(' + ','.join(f'w{i}' for i in range(len(rows))) + ')',
         '在各方案的最大后悔值中取最小；相同者全部入选。', 'pick-min-of-max', dict(axis='row-maxima'))
    scene = dict(type='matrix', direction=direction, unit=unit, rows=rows, columns=columns,
                 cells=cells, reveal_step='least')
    result = _author(dict(method, formula=formula), generated_at, inputs, steps, None, scene, actions)
    qp_steps.evaluate(result['qp_steps'])
    return dict(formula=formula, **result)


def partial_bars(block, step_ids):
    """Bind selected direct comparisons in a validated method; never infer units."""
    import qp_steps
    inputs = {x['id']: x for x in block['inputs']}
    steps = {s['id']: s for s in block['steps']}
    frames, refs = [], []
    for sid in step_ids:
        _require(sid in steps, 'step', 'REF')
        tree, _ = qp_steps._parse(steps[sid].get('expr', ''))
        _require(tree[0] in ('-', '/') and tree[1][0] == tree[2][0] == 'name', 'step', 'EXPRESSION')
        a, b = tree[1][1], tree[2][1]
        _require(a in inputs and b in inputs, 'base/other', 'REF')
        refs.extend((a, b))
        frames.append(dict(step=sid, action='compare' if tree[0] == '-' else 'ratio',
                           base=dict(ref=a), other=dict(ref=b), end=dict(ref=sid)))
    _require(frames, 'steps', 'COUNT')
    scene = dict(type='bars', partial=True, unit=inputs[refs[0]].get('unit', ''), bars=list(dict.fromkeys(refs)))
    visual = dict(version=1, basis_hash=basis_hash(block), scene=scene, steps=frames)
    _validate(visual, block)
    return visual


def earned_value(method, *, pv, ev, ac, generated_at, unit=''):
    """Author independent performance comparisons, not forecasts or progress calculations."""
    if method['type'] != 'calculation':
        raise ValueError('TYPE: 仅适用于挣值偏差计算卡')
    inputs = [dict(id=key, label=label, example=value, min=0, unit=unit) for key, label, value in (
        ('pv', '计划价值 PV', pv), ('ev', '挣值 EV', ev), ('ac', '实际成本 AC', ac))]
    meanings = {'pv': ('进度落后', '进度符合计划', '进度超前'),
                'ac': ('成本超支', '成本与挣值相等', '成本节约')}
    steps, actions = [], []
    for key, other, op, question in (
        ('sv', 'pv', '-', '已完成工作的预算价值比计划多了多少？'),
        ('cv', 'ac', '-', '已完成工作的预算价值比实际花费多了多少？'),
        ('spi', 'pv', '/', '完成的工作价值是计划的多少倍？'),
        ('cpi', 'ac', '/', '每单位实际花费换回多少预算价值？'),
    ):
        ratio = op == '/'
        threshold = '1' if ratio else '0'
        prediction = '比值会小于、等于还是大于一？分母能否为零？' if ratio else '差额是负、零还是正？'
        verdicts = [dict(test=sign + threshold, text=f'{key.upper()}{sign}{threshold}，{meaning}')
                    for sign, meaning in zip('<=>', meanings[other])]
        steps.append(dict(id=key, title=f'{key.upper()}：{question}', expr=f'ev{op}{other}',
                          unit='' if ratio else unit, verdicts=verdicts,
                          explain=f'先预测：比较 EV 和 {other.upper()}，{prediction}'))
        actions.append(dict(step=key, action='ratio' if ratio else 'compare', base=dict(ref='ev'),
                            other=dict(ref=other), end=dict(ref=key)))
    return _author(method, generated_at, inputs, steps, dict(type='independent-comparisons'),
                   dict(type='bars', unit=unit, bars=['ev', 'pv', 'ac']), actions)


DEMO = '按年末收付（演示约定）'


def payback(method, amounts, *, last_year, generated_at, convention=None, evidence='', unit=''):
    """Author one card from signed annual net flows; never infer a crossing."""
    if type(last_year) is not int or not 1 <= last_year <= 39 or len(amounts) != last_year + 1:
        raise ValueError('COUNT: 期初至原题末年必须逐年提供净额')
    if convention is None:
        convention, evidence = 'year_end', DEMO
    elif convention not in ('year_end', 'uniform_within_period') or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError('CONVENTION: 指定口径须提供题干或解析依据')
    inputs = [dict(id=f'cf{i}', label=f'第 {i} 年净现金流', example=x, unit=unit)
              for i, x in enumerate(amounts)]
    periods = [dict(id=f'year{i}', label=f'第 {i} 年末') for i in range(len(inputs))]
    steps, actions = [], []
    start = inputs[0]['id']
    for i, item in enumerate(inputs[1:], 1):
        flow, end = item['id'], f's{i}'
        steps.append(dict(id=end, title=f'第 {i} 年末，累计净额是多少？', expr=f'{start}+{flow}',
                          explain='先预测：加上本年净现金流，累计净额会是负数、零还是正数？'))
        actions.append(dict(step=end, action='accumulate', hint='从 {start} 加上 {change}，得到 {end}。',
                            start=dict(ref=start, cell=f'year{i-1}.balance', label='上期累计'),
                            change=dict(ref=flow, cell=f'year{i}.flow', label='本期净现金流'),
                            end=dict(ref=end, cell=f'year{i}.balance', label='本期累计')))
        start = end
    scope = dict(type='cashflow-first-crossing', convention=convention, initial=inputs[0]['id'],
                 flows=[x['id'] for x in inputs[1:]], balances=[x['id'] for x in steps],
                 templates=dict(remaining='还有 {remaining} 待收回', exact='累计恰好归零，第 {year} 年末回收',
                                year_end='累计首次转正，第 {year} 年末回收',
                                uniform_within_period='第 {year} 年内回收，回收期为 {payback} 年',
                                unrecovered='给定期间内尚未回收', after='此前已收回，本期继续累计'))
    scene = dict(type='cashflow', unit=unit, periods=periods,
                 rows=[dict(id='flow', label='净现金流'), dict(id='balance', label='累计净额')])
    return dict(_author(method, generated_at, inputs, steps, scope, scene, actions), qp_convention_basis=evidence)


def check_card(method, findings):
    """Run after steps validation. Never turn a broken scope into a plain editable block."""
    block = method.get('qp_steps', {})
    scope = block.get('qp_method_scope')
    mid = method['id']
    if scope and scope['type'] == 'cashflow-first-crossing':
        basis = method.get('qp_convention_basis')
        if not isinstance(basis, str) or not basis.strip() or DEMO in basis:
            findings.append(dict(id=mid, code='METHOD_CONVENTION_REVIEW', reason=DEMO, status='review_required'))
            method['qp_convention_basis'] = DEMO
            if scope['convention'] != 'year_end':
                del method['qp_steps']
                findings.append(dict(id=mid, code='METHOD_QP_STEPS_DROPPED', errors=['CONVENTION: 缺少年内均匀依据']))
                scope = block = None
    if not scope and 'qp_visual' not in method:
        return
    try:
        _require(scope or (block and block['kind'] == 'method'), 'qp_method_scope', 'UNSUPPORTED' if block else 'SOURCE')
        _require('qp_visual' in method, 'qp_visual', 'MISSING')
        _require(not getattr(method, 'duplicate', False), 'method', 'DUPLICATE_KEY')
        _validate(method['qp_visual'], block)
        return
    except Invalid as exc:
        field, reason = exc.args
    except (ValueError, RecursionError, OverflowError):
        field, reason = 'qp_visual', 'DECODE'
    visual = method.pop('qp_visual', None)
    finding = dict(id=mid, code='METHOD_QP_VISUAL_DROPPED', field=field, reason=reason)
    scene = visual.get('scene') if isinstance(visual, dict) else None
    if isinstance(scene, dict) and scene.get('type') == 'matrix':
        finding['scene'] = 'matrix'
    findings.append(finding)
