"""Run with -I -S against one extracted install, optionally using a separate reader."""
from importlib import import_module
import json
from pathlib import Path
import re
import sys

app = Path(sys.argv[1]).resolve()
refs = app / 'references'
reader = len(sys.argv) == 3
if reader:
    web = Path(sys.argv[2]).resolve()
    sys.path[:0] = [str(web), str(web.parent)]
else:
    sys.path.insert(0, str(app))
qp_steps = import_module('src.ruankao.qp_steps' if reader else 'qp_steps')
courses = import_module('qp_graph_courses')
import qp_visual as visual
if not reader:
    from case_contract import validate_cases_methods
    assert qp_steps.validate(json.load(sys.stdin))[0]

samples = {
    'payback': 'cashflow', 'earned-value': 'bars', 'partial-bars': 'bars 部分绑定',
    'matrix': 'matrix', 'aoa-contrast': 'aoa', 'decision': 'decision',
    'cpm': 'activity-on-node', 'channels': 'undirected-pairs',
    'directed-weighted': 'directed-weighted', 'plane': 'plane',
}
rows = (refs / 'visual-index.md').read_text(encoding='utf-8').splitlines()
links = []
for row in rows:
    if row.startswith('| ') and not row.startswith('| 教学关系'):
        relation, component, fields, link, fallback = row.strip('|').split('|')
        name, = re.findall(r'\]\(([^)]+)\.json\)', link)
        assert all(s.strip() for s in (relation, fields, fallback))
        assert component.split('·')[0].strip().removeprefix('node-link/') == samples[name]
        links.append(name)
assert sorted(links) == sorted(p.stem for p in refs.glob('*.json')) == sorted(samples)


def check(name, sample):
    index = sample.get('index', {})
    method = sample.get('method', {})
    expected = sample.get('expected', sample)
    card = method | expected
    v = card['qp_visual']
    scene = v['scene']
    assert scene.get('mode', scene['type']) == samples[name].split()[0], name
    assert scene.get('partial', False) is (name == 'partial-bars')
    block, lesson = card.get('qp_steps'), card.get('lesson')
    if block:
        assert qp_steps.validate(block)[0], name
        assert qp_steps.basis_hash(card['title'], card['formula']) == block['provenance']['basis_hash']
        qp_steps.evaluate(block)
    if name in ('payback', 'earned-value', 'partial-bars', 'matrix'):
        visual._validate(v, block)
    elif reader:
        v2 = import_module('qp_visual_v2')
        if name in ('cpm', 'channels', 'directed-weighted'):
            courses.course_basis(index, card, lesson, v)
        elif name == 'decision':
            lesson = dict(lesson, hash=v2.lesson_basis(index, card, lesson))
        elif name == 'aoa-contrast':
            lesson = dict(lesson, hash=v2.digest(lesson))
        v2.validate(v, lesson or block)
    if reader:
        return

    import qp_decision, qp_lesson, qp_trace
    findings = []
    if name == 'partial-bars':
        assert visual.partial_bars(block, ['d', 'f']) == v
    elif name == 'matrix':
        assert visual.minimax_regret(method, **sample['args']) == expected
    elif name == 'aoa-contrast':
        qp_lesson.validate_visual(v, lesson, qp_lesson.digest(lesson))
    elif name in ('cpm', 'channels'):
        assert courses.teaching_course(index, method, **sample['args']) == expected
        courses.check_courses(index, dict(method, graph_courses=[expected]), findings)
    elif name == 'decision':
        assert qp_decision.teaching_decision(index, method, **sample['args']) == expected
        qp_lesson.check_lesson(index, card, findings)
    elif name in ('directed-weighted', 'plane'):
        if name == 'plane':
            assert qp_trace.plane_visual(block, **sample['args']) == v
        else:
            assert qp_trace.shortest_course(index, method, **sample['args']) == expected
        qp_trace.check_trace(index, card, findings)
    assert not findings, (name, findings)


for name in samples:
    check(name, json.loads((refs / (name+'.json')).read_bytes()))
    print('reader' if reader else 'install', name, 'OK')
