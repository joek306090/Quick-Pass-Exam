"""Source-bound calculation overlays. No evaluated metrics in the graph."""
from qp_lesson import _ids, activities, digest
from qp_visual import Invalid, _compact, _label, _object, _require


OPS = {'EF': 'forward', 'ES': 'forward', 'LS': 'backward', 'LF': 'backward', 'TF': 'float', 'FF': 'float'}
PAIR_ACTIONS = {'add-edge', 'mark-double-count', 'show-channels', 'show-double', 'show-group-count', 'verify-count'}


def validate(visual, lesson):
    _object(visual, 'qp_visual', 'version basis scene steps')
    _object(visual['basis'], 'basis', 'kind hash')
    _require(type(visual['version']) is int and visual['version'] == 2, 'version', 'VERSION')
    kind = visual['basis']['kind']
    _require(kind in ('cpm', 'pairs', 'directed-weighted'), 'basis.kind', 'MODE')
    _object(lesson, 'lesson', 'topic question_ref sources reveal_step steps' + (' input start_boundary' if kind == 'cpm' else ''))
    _require(len(_compact(visual)) <= 49152 and len(_compact(lesson)) <= 49152, 'lesson', 'SIZE')
    _label(lesson['topic'], 'topic', 64)
    _label(lesson['question_ref'], 'question_ref', 64)
    sources = _ids(lesson['sources'], 'sources', 8)
    for s in sources.values():
        _object(s, 'source', 'id source_id page')
        _label(s['source_id'], 'source_id', 100)
        _require(type(s['page']) is int and s['page'] >= 1, 'page', 'SOURCE')
    text = _ids(lesson['steps'], 'steps', 128)
    for s in text.values():
        _object(s, 'text', 'id title explain source')
        _label(s['title'], 'title', 80)
        _label(s['explain'], 'explain', 240)
        _require(s['source'] in sources, 'source', 'REF')
    _require(lesson['reveal_step'] == next(reversed(text)), 'reveal_step', 'REF')
    scene, steps = visual['scene'], visual['steps']
    table = {}
    boundary = None
    _require(isinstance(steps, list) and len(steps) == len(text), 'steps', 'COUNT')
    if kind == 'directed-weighted':
        from qp_shortest import validate_trace
        return validate_trace(visual, lesson)
    if kind == 'pairs':
        _object(scene, 'scene', 'type mode layout channels demo_people')
        _require((scene['type'],scene['mode'],scene['layout']) == ('node-link','undirected-pairs','paired'), 'mode', 'MODE')
        _require(type(scene['channels']) is int and 0 <= scene['channels'] <= 499_999_500_000
                 and type(scene['demo_people']) is int and scene['demo_people'] == 4, 'channels', 'DOMAIN')
        basis = [lesson, scene]
    else:
        data = lesson['input']
        _object(data, 'cpm', 'schemaVersion activities')
        _require(data['schemaVersion'] == 'cpm-step-input-v1', 'cpm', 'VERSION')
        table = activities(data['activities'])
        boundary = lesson['start_boundary']
        _require(boundary is None or (boundary in table and table[boundary]['duration'] == 0
                 and all(boundary not in r['predecessors'] for r in table.values())), 'start_boundary', 'DOMAIN')
        _object(scene, 'scene', 'type mode layout nodes edges')
        _require((scene['type'],scene['mode'],scene['layout']) == ('node-link','activity-on-node','layered'), 'mode', 'MODE')
        nodes = _ids(scene['nodes'],'nodes',40)
        _require(nodes.keys() == table.keys(), 'nodes', 'COVERAGE')
        for n in nodes.values():
            _object(n, 'node', 'id role')
            _require(n['role'] == 'activity', 'role', 'MODE')
        deps = {(p,k) for k,r in table.items() for p in r['predecessors']}
        _require(isinstance(scene['edges'], list) and len(scene['edges']) == len(deps), 'edges', 'DEPENDENCIES')
        edges = _ids(scene['edges'],'edges',256) if deps else {}
        _require(not edges.keys() & nodes.keys(), 'edges', 'DUPLICATE_ID')
        for e in edges.values():
            _object(e, 'edge', 'id role from to')
            _require(e['role'] == 'dependency', 'role', 'MODE')
        _require({(e['from'],e['to']) for e in edges.values()} == deps, 'edges', 'DEPENDENCIES')
        basis = data
    _require(visual['basis']['hash'] == digest(basis), 'basis', 'STALE')
    for step, s in zip(text, steps):
        try:
            _object(s, 'step', 'step action' if kind == 'pairs' else 'step action target op')
            _require(s['step'] == step, 'step', 'REF')
            if kind == 'pairs':
                _require(s['action'] in PAIR_ACTIONS, 'action', 'ACTION')
                continue
            _require(isinstance(s['target'], str), 'target', 'REF')
            target = s['target'].split('.')
            act, op = s['action'], s['op']
            if act == 'focus-neighbors':
                _require(boundary is None or op == 'forward', 'op', 'DOMAIN')
                _require(len(target) == 1 and target[0] in table and op in OPS.values(), 'target', 'REF')
            elif act == 'reveal-metric':
                _require(len(target) == 2 and target[0] in table and target[1] in OPS and OPS[target[1]] == op, 'target', 'REF')
                if boundary is not None:
                    _require(op != 'backward' and target[1] != 'TF' and (target[0] != boundary or target[1] == 'ES'), 'target', 'DOMAIN')
            else:
                _require(boundary is None and act == 'highlight-path' and step == lesson['reveal_step'] and len(target) == 1
                         and (op == 'critical' and target[0] == 'all' or op == 'control' and target[0] in table), 'action', 'ACTION')
        except Invalid as exc:
            exc.step = step
            raise


def check_source(index, method, lesson):
    ref = lesson['question_ref']
    if ref in method.get('question_ids', []):
        rows = [(q, q, {q['source_page']}) for q in index['questions'] if q['id'] == ref]
    else:
        _require(ref in method.get('sub_question_ids', []), 'question_ref', 'BINDING')
        rows = [(c, q, set(q['source_pages'])) for c in index['cases'] for q in c['sub_questions']
                if q['id'] == ref and method['id'] in q['method_ids']]
    _require(len(rows) == 1, 'question_ref', 'SOURCE')
    stem, q, pages = rows[0]
    sid = stem['source_id']
    answer = q.get('reference_answer', {})
    if answer.get('status') == 'verified' and answer.get('source_id') == sid and answer.get('sub_question_id') == ref:
        pages.update(answer['source_pages'])
    found = [s for s in index['sources'] if s['id'] == sid]
    _require(len(found) == 1, 'source', 'SOURCE')
    for s in lesson['sources']:
        _require(s['source_id'] == sid and s['page'] in pages and s['page'] <= found[0]['page_count'], 'page', 'SOURCE')


def teaching_course(index, method, *, topic, question_ref, sources, steps,
                    activities=None, start_boundary=None, channels=None) -> dict:
    """Author text and actions together; derive the graph from the table, never from results."""
    _require((activities is None) != (channels is None), 'input', 'MODE')
    _require(isinstance(steps, list) and 0 < len(steps) <= 128, 'steps', 'COUNT')
    text, actions = [], []
    for frame in steps:
        _object(frame, 'frame', 'id title explain source action' + (' target op' if activities is not None else ''))
        action = dict(frame)
        text.append({k: action.pop(k) for k in ('id', 'title', 'explain', 'source')})
        actions.append(dict(step=text[-1]['id'], **action))
    lesson: dict = dict(topic=topic, question_ref=question_ref, sources=sources, steps=text, reveal_step=text[-1]['id'])
    if activities is None:
        _require(start_boundary is None, 'start_boundary', 'DOMAIN')
        scene = dict(type='node-link', mode='undirected-pairs', layout='paired', channels=channels, demo_people=4)
        basis = dict(kind='pairs', hash=digest([lesson, scene]))
    else:
        data = dict(schemaVersion='cpm-step-input-v1', activities=activities)
        lesson.update(input=data, start_boundary=start_boundary)
        nodes = [dict(id=r['id'], role='activity') for r in activities]
        edges = []
        used = {n['id'] for n in nodes}
        for i, row in enumerate(activities):
            for pred in row['predecessors']:
                key = f"d{i}_{pred}_{row['id']}"
                j = len(edges)
                while len(key) > 16 or key in used:
                    key = f'd{j}'
                    j += 1
                used.add(key)
                edges.append({'id': key, 'role': 'dependency', 'from': pred, 'to': row['id']})
        scene = dict(type='node-link', mode='activity-on-node', layout='layered', nodes=nodes, edges=edges)
        basis = dict(kind='cpm', hash=digest(data))
    visual = dict(version=2, basis=basis, scene=scene, steps=actions)
    validate(visual, lesson)
    check_source(index, method, lesson)
    return dict(lesson=lesson, qp_visual=visual)


def check_courses(index, method, findings):
    try:
        courses = method['graph_courses']
        _require(method['type'] == 'calculation', 'method', 'TYPE')
        _require(not getattr(method, 'duplicate', False), 'method', 'DUPLICATE_KEY')
        _require(isinstance(courses, list) and 0 < len(courses) <= 4, 'graph_courses', 'COUNT')
        seen = set()
        for item in courses:
            _object(item, 'course', 'lesson qp_visual')
            lesson = item['lesson']
            validate(item['qp_visual'], lesson)
            check_course_source(index, method, lesson, item['qp_visual'])
            ref = lesson['question_ref']
            _require(ref not in seen, 'question_ref', 'DUPLICATE_ID')
            seen.add(ref)
        return
    except Invalid as exc:
        field, reason = exc.args
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        field, reason = 'graph_courses', 'DECODE'
    del method['graph_courses']
    findings.append(dict(id=method['id'], code='METHOD_GRAPH_COURSES_DROPPED', field=field, reason=reason))


def check_course_source(index, method, lesson, visual):
    if visual['basis']['kind'] != 'directed-weighted':
        return check_source(index, method, lesson)
    refs = method.get('question_ids', [])
    _require(method.get('qp_steps', {}).get('kind') == 'trace' and lesson['question_ref'] in refs, 'trace', 'MODE')
    for ref in refs:
        check_source(index, method, dict(lesson, question_ref=ref))
