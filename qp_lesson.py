"""Source-bound answering lessons; AOA and schedule decisions."""
import hashlib
import re

from qp_visual import Invalid, _compact, _label, _object, _require


def digest(value):
    return hashlib.sha256(_compact(value)).hexdigest()


def _order(parents):
    from graphlib import TopologicalSorter, CycleError
    try:
        return list(TopologicalSorter(parents).static_order())
    except CycleError:
        raise Invalid('graph', 'CYCLE') from None


def _direct(parents):
    """Transitive reduction of a DAG, independently on each side."""
    ancestors, direct = {}, {}
    for k in _order(parents):
        indirect = set().union(*(ancestors[p] for p in parents[k]))
        direct[k] = parents[k] - indirect
        ancestors[k] = parents[k] | indirect
    return direct


def aoa_predecessors(nodes, edges, rows):
    expected = {r['id']: set(r['predecessors']) for r in rows}
    incoming = {k: [] for k in nodes}
    parents = {k: set() for k in nodes}
    starts, pairs, works = set(), set(), {}
    for e in edges:
        a, b = e['from'], e['to']
        _require(a in parents and b in parents, 'edge', 'ENDPOINT')
        incoming[b].append(e)
        starts.add(a)
        parents[b].add(a)
        if e['role'] == 'dummy':
            _object(e, 'edge', 'id role from to duration')
            _require(type(e['duration']) is int and e['duration'] == 0, 'duration', 'DUMMY_DURATION')
        else:
            _object(e, 'edge', 'id role from to activity_ref')
            ref = e['activity_ref']
            _require(e['role'] == 'work' and ref in expected and ref not in works, 'activity_ref', 'ACTIVITY')
            _require((a, b) not in pairs, 'edge', 'PARALLEL')
            pairs.add((a, b))
            works[ref] = a
    _require(works.keys() == expected.keys(), 'edges', 'COVERAGE')
    order = _order(parents)
    _require(sum(not v for v in incoming.values()) == len(parents.keys() - starts) == 1, 'nodes', 'TERMINALS')
    nearest = {}
    for k in order:
        nearest[k] = set()
        for e in incoming[k]:
            if e['role'] == 'dummy':
                nearest[k].update(nearest[e['from']])
            else:
                nearest[k].add(e['activity_ref'])
    actual = _direct({ref: nearest[a] for ref, a in works.items()})
    for ref, wanted in _direct(expected).items():
        _require(not actual[ref] - wanted, 'predecessors', 'EXTRA_PREDECESSOR')
        _require(not wanted - actual[ref], 'predecessors', 'MISSING_PREDECESSOR')
    return actual


def _ids(items, field, limit):
    _require(isinstance(items, list) and 0 < len(items) <= limit, field, 'COUNT')
    ids = {}
    for item in items:
        _require(isinstance(item, dict) and not getattr(item, 'duplicate', False), field)
        k = item.get('id')
        _require(isinstance(k, str) and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,15}', k), field, 'ID')
        _require(k not in ids, field, 'DUPLICATE_ID')
        ids[k] = item
    return ids


def activities(rows):
    table = _ids(rows, 'activities', 40)
    for r in rows:
        _object(r, 'activity', 'id duration predecessors')
        d, ps = r['duration'], r['predecessors']
        _require(type(d) is int and 0 <= d <= 100000, 'duration')
        _require(isinstance(ps, list) and len(ps) < len(table) and all(p in table for p in ps)
                 and len(set(ps)) == len(ps), 'predecessors', 'REF')
    _order({k: r['predecessors'] for k, r in table.items()})
    return table


def lesson_evidence(index, method, lesson):
    qid = lesson['sub_question_id']
    _require(qid in method['sub_question_ids'] and not getattr(method, 'duplicate', False), 'method', 'BINDING')
    matches = [(c, q) for c in index['cases'] for q in c['sub_questions'] if q['id'] == qid]
    _require(len(matches) == 1, 'sub_question_id', 'SOURCE')
    case, q = matches[0]
    answer = q['reference_answer']
    sid = case['source_id']
    sources = [s for s in index['sources'] if s['id'] == sid]
    _require(len(sources) == 1 and method['id'] in q['method_ids'] and answer['source_id'] == sid
             and answer['status'] == 'verified' and answer['sub_question_id'] == qid, 'case', 'SOURCE')
    pages = {'table': q['source_pages'], 'answer': answer['source_pages']}
    extras = {}
    textbooks = set()
    if 'decision' in lesson:
        metric_id = lesson['decision']['metric_question_id']
        metric = [r for r in case['sub_questions'] if r['id'] == metric_id and r['id'] != qid]
        _require(len(metric) == 1, 'metric_question_id', 'SOURCE')
        metric_answer = metric[0]['reference_answer']
        _require(metric_answer['source_id'] == sid and metric_answer['status'] == 'verified'
                 and metric_answer['sub_question_id'] == metric_id, 'metric_question_id', 'SOURCE')
        pages['metrics'] = metric_answer['source_pages']
        textbooks = {'control', 'changes', 'evm'}
        for ref in lesson['sources']:
            if ref['id'] not in textbooks:
                continue
            records = [r for r in index['sources'] if r['id'] == ref['source_id']]
            _require(len(records) == 1 and records[0]['role'] == 'teaching_material'
                     and type(ref['page']) is int and 1 <= ref['page'] <= records[0]['page_count'], 'page', 'SOURCE')
            extras[records[0]['id']] = records[0]
    _require({s['id'] for s in lesson['sources']} == pages.keys() | textbooks, 'sources', 'SOURCE')
    for s in lesson['sources']:
        if s['id'] not in pages:
            continue
        page = s['page']
        _require(s['source_id'] == sid and type(page) is int and 1 <= page <= sources[0]['page_count']
                 and page in pages[s['id']], 'page', 'SOURCE')
    return case, dict(exam=sources[0], textbooks=extras) if textbooks else sources[0]


def lesson_basis(index, method, lesson):
    _require(method['type'] == 'answering', 'method', 'TYPE')
    _require(isinstance(lesson, dict), 'lesson')
    # Text-only answers have no activity table. Never invent one for a drawing player.
    fields = 'sub_question_id sources steps'
    if 'decision' in lesson:
        fields += ' decision'
    elif 'activities' in lesson:
        fields += ' activities'
        activities(lesson['activities'])
    _object(lesson, 'lesson', fields)
    _require(len(_compact(lesson)) <= 49152, 'lesson', 'SIZE')
    sources = _ids(lesson['sources'], 'sources', 8)
    for s in sources.values():
        _object(s, 'source', 'id source_id page')
    if 'decision' in lesson:
        from qp_decision import validate_data
        validate_data(lesson['decision'], sources)
    for step in _ids(lesson['steps'], 'steps', 128).values():
        _object(step, 'text', 'id title explain source')
        _label(step['title'], 'title', 60)
        _label(step['explain'], 'explain', 240)
        _require(step['source'] in sources, 'source', 'REF')
    case, source = lesson_evidence(index, method, lesson)
    # Bind the serialized representation, including generation review's nulls.
    def with_figure(item: dict) -> dict:
        value = item.get('needs_figure')
        return dict(item, needs_figure=value if type(value) is bool else None)

    case = with_figure(case)
    case['sub_questions'] = [with_figure(q) for q in case['sub_questions']]
    card = {k: v for k, v in method.items() if k not in ('qp_visual', 'lesson')}
    return digest([card, case, source, lesson])


def validate_visual(v, data, expected_hash):
    _object(v, 'qp_visual', 'version basis scene steps')
    _require(type(v['version']) is int and v['version'] == 2, 'version', 'VERSION')
    _require(len(_compact(v)) <= 49152, 'qp_visual', 'SIZE')
    _object(v['basis'], 'basis', 'kind hash')
    _require(v['basis'] == dict(kind='lesson', hash=expected_hash), 'basis', 'STALE')
    if 'decision' in data:
        from qp_decision import validate_scene
        _require(isinstance(v['scene'], dict) and v['scene'].get('type') == 'decision', 'scene', 'SCENE')
        return validate_scene(v['scene'], v['steps'], data)
    _require('activities' in data, 'activities', 'SOURCE')
    scene, steps = v['scene'], v['steps']
    _object(scene, 'scene', 'type mode layout nodes edges')
    _require(scene['type'] == 'node-link' and scene['layout'] == 'layered', 'scene', 'SCENE')
    _require(scene['mode'] == 'aoa', 'mode', 'MODE')
    table = activities(data['activities'])
    nodes = _ids(scene['nodes'], 'nodes', 64)
    _require(isinstance(steps, list) and 0 < len(steps) <= 128, 'steps', 'COUNT')
    for n in nodes.values():
        _object(n, 'node', 'id role label')
        _require(n['role'] == 'event', 'role', 'MODE')
        _label(n['label'], 'label', 3)
    _require(len({n['label'] for n in nodes.values()}) == len(nodes), 'label', 'DUPLICATE_ID')
    edges = _ids(scene['edges'], 'edges', 96)
    _require(not nodes.keys() & edges.keys(), 'edges', 'DUPLICATE_ID')
    aoa_predecessors(nodes, scene['edges'], data['activities'])
    seen, drawn = set(), set()
    _require(len(steps) == len(data['steps']), 'steps', 'COUNT')
    for s, text in zip(steps, data['steps']):
        try:
            _object(s, 'step', 'step action target')
            _require(s['step'] == text['id'], 'step', 'REF')
            a, t = s['action'], s['target']
            if a == 'focus-source':
                _require(t in table, 'target', 'REF')
            elif a == 'add-node':
                _require(t in nodes and t not in seen, 'target', 'NODE')
                seen.add(t)
            elif a == 'add-edge':
                _require(t in edges and t not in drawn, 'target', 'EDGE')
                _require({edges[t]['from'],edges[t]['to']} <= seen, 'target', 'NOT_VISIBLE')
                drawn.add(t)
            else:
                _require(a == 'verify-predecessors', 'action', 'ACTION')
                _require(t == 'all' and s is steps[-1] and drawn == edges.keys(), 'target', 'VERIFY')
        except Invalid as exc:
            exc.step = text['id']
            raise
    _require(steps[-1]['action'] == 'verify-predecessors', 'steps', 'VERIFY')


def teaching_lesson(index, method, *, sub_question_id, table_page, answer_page, steps,
                    activities=None, nodes=None, edges=None):
    """Split authored frames into text and optional actions. Use final package records."""
    ids = [c['source_id'] for c in index['cases']
           if any(q['id'] == sub_question_id for q in c['sub_questions'])]
    _require(len(ids) == 1, 'sub_question_id', 'SOURCE')
    sources = [dict(id=key, source_id=ids[0], page=page)
               for key, page in [('table', table_page), ('answer', answer_page)]]
    lesson = dict(sub_question_id=sub_question_id, sources=sources, steps=[])
    drawing = any(x is not None for x in (activities, nodes, edges))
    actions = []
    for frame in steps:
        text = dict(frame)
        if drawing:
            actions.append(dict(step=text.get('id'), action=text.pop('action', None),
                                target=text.pop('target', None)))
        lesson['steps'].append(text)
    if drawing:
        lesson['activities'] = activities
    h = lesson_basis(index, method, lesson)
    if not drawing:
        return dict(lesson=lesson)
    scene = dict(type='node-link', mode='aoa', layout='layered', nodes=nodes, edges=edges)
    visual = dict(version=2, basis=dict(kind='lesson', hash=h), scene=scene, steps=actions)
    validate_visual(visual, lesson, h)
    return dict(lesson=lesson, qp_visual=visual)


def check_lesson(index, method, findings):
    layer = 'lesson'
    try:
        h = lesson_basis(index, method, method['lesson'])
        layer = 'qp_visual'
        if layer in method or 'activities' in method['lesson'] or 'decision' in method['lesson']:
            _require(layer in method, layer, 'MISSING')
            validate_visual(method[layer], method['lesson'], h)
        return
    except Invalid as exc:
        field, reason = exc.args
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        field, reason = layer, 'DECODE'
    method.pop(layer, None)
    method.pop('qp_visual', None)
    findings.append(dict(id=method['id'], code='METHOD_' + layer.upper() + '_DROPPED',
                         field=field, reason=reason))
