"""Synthetic protocol vectors. Set QP_READER_DIR to cross-check the reader in isolation."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qp_decision import OPTIONS, teaching_decision
from qp_graph_courses import check_courses, teaching_course
from qp_lesson import check_lesson


def sample() -> tuple[dict, dict, dict, dict, dict]:
    def question(key):
        return dict(id=key, method_ids=['demo'], source_pages=[1], needs_figure=None,
                    reference_answer=dict(source_id='paper', sub_question_id=key, status='verified', source_pages=[2]))

    index = dict(cases=[dict(source_id='paper', needs_figure=None, sub_questions=[question('task'), question('data')])],
                 sources=[dict(id='paper', page_count=2), dict(id='book', role='teaching_material', page_count=3)])
    card = dict(id='demo', type='calculation', sub_question_ids=['task'], title='练习')
    sources = [dict(id='table', source_id='paper', page=1)]
    step = dict(id='read', title='定位', explain='从题表读取已知量。', source='table')
    args = dict(topic='示例', question_ref='task', sources=sources)
    rows = [dict(id='A', duration=1, predecessors=[]), dict(id='B', duration=0, predecessors=['A'])]
    graph = teaching_course(index, card, **args, activities=rows, start_boundary='B', steps=[
        dict(step, action='reveal-metric', target='A.EF', op='forward')])
    pairs = teaching_course(index, card, **args, channels=6, steps=[dict(step, action='show-channels')])
    refs = sources + [dict(id=k, source_id='paper', page=2) for k in ('answer', 'metrics')]
    refs += [dict(id=k, source_id='book', page=3) for k in ('evm', 'changes', 'control')]
    options = [dict(id=k, title=k, condition='核对限制条件', cost='核对增量成本', source='answer')
               for k in sorted(OPTIONS)]
    data = dict(scenario='进度复盘', metric_question_id='data', facts={'budget-approved': 'unknown'}, options=options,
                metrics={k: dict(day=1, scope='项目', unit='元', value=v) for k, v in zip(('ev','pv','ac'), (6,8,5))},
                calculation_notes=dict(ev='完成量', pv='计划量', ac='实际支出'))
    steps = [dict(step, id=f's{i}', title=name, source=source) for i, (name, source) in enumerate([
        ('情境','table'), ('指标','metrics'), *((o['title'],o['source']) for o in options), ('归纳','answer')])]
    answer: dict = dict(card, type='answering')
    answer.update(teaching_decision(index, answer, sub_question_id='task', decision=data, sources=refs, steps=steps))
    return index, card, graph, pairs, answer


def test_golden():
    index, card, graph, pairs, answer = sample()
    for item in (graph, pairs):
        findings = []
        check_courses(index, dict(card, graph_courses=[item]), findings)
        assert not findings
    check_lesson(index, answer, findings)
    assert not findings
    hashes = [item['qp_visual']['basis']['hash'] for item in (graph, pairs, answer)]
    assert hashes == GOLDEN
    if os.environ.get('QP_READER_DIR'):
        subprocess.run([sys.executable, '-I', '-c', '''
import sys, json
sys.path.insert(0,sys.argv[1])
import qp_visual_v2 as reader, qp_graph_courses as courses
index, card, graph, pairs, answer = json.load(sys.stdin)
for item in (graph, pairs):
    courses.validate(item['qp_visual'], item['lesson'])
    courses.source_basis(index, card, item['lesson'])
h = reader.lesson_basis(index, answer, answer['lesson'])
reader.validate(answer['qp_visual'], dict(answer['lesson'], hash=h))
''', os.environ['QP_READER_DIR']], input=json.dumps([index, card, graph, pairs, answer]), text=True, check=True)


@pytest.mark.parametrize('reason', ['DOMAIN', 'DEPENDENCIES', 'DUPLICATE_ID', 'SOURCE', 'ACTION', 'STALE', 'TEXT'])
def test_graph_fallback(reason):
    index, card, graph, pairs, _ = sample()
    course = pairs if reason == 'ACTION' else graph
    v = course['qp_visual']
    if reason == 'DOMAIN':
        v['steps'][0].update(target='A.TF', op='float')
    elif reason == 'DEPENDENCIES':
        v['scene']['edges'].clear()
    elif reason == 'SOURCE':
        course['lesson']['sources'][0]['page'] = 3
    elif reason == 'ACTION':
        v['steps'][0]['action'] = 'highlight-path'
    elif reason == 'STALE':
        course['lesson']['input']['activities'][0]['duration'] = 2
    elif reason == 'TEXT':
        course['lesson']['steps'][0]['title'] = '<script>'
    actual = dict(card, graph_courses=[course, course] if reason == 'DUPLICATE_ID' else [course])
    findings = []
    check_courses(index, actual, findings)
    assert actual == card and findings[0]['reason'] == reason


@pytest.mark.parametrize('reason', ['FIELDS', 'ENUM', 'SOURCE', 'ACTION', 'STALE'])
def test_decision_fallback(reason):
    index, _, _, _, card = sample()
    data = card['lesson']['decision']
    if reason == 'FIELDS':
        data['options'][0]['correct'] = True
    elif reason == 'ENUM':
        data['facts']['budget-approved'] = 'maybe'
    elif reason == 'SOURCE':
        index['cases'][0]['sub_questions'][1]['reference_answer']['status'] = 'missing'
    elif reason == 'ACTION':
        card['qp_visual']['steps'][0]['action'] = 'conclusion'
    else:
        index['sources'][1]['page_count'] += 1
    findings = []
    check_lesson(index, card, findings)
    assert 'qp_visual' not in card and card['title'] == '练习' and findings[0]['reason'] == reason
    assert ('lesson' in card) == (reason in ('ACTION', 'STALE'))


def test_graph_redo_isolated_and_retryable(tmp_path):
    from generator import ContractError, generate_package
    shutil.copytree(ROOT / 'examples/cases', tmp_path / 'src')
    path = tmp_path / 'src/agent-content-cases.json'
    payload = json.loads(path.read_text())
    card = payload['methods'][2]

    def pack(name, **kwargs):
        path.write_text(json.dumps(payload))
        return generate_package(path, tmp_path / name, profile_name='ruankao-xitixiangmu', agent_content=True, **kwargs)

    old = pack('old')
    index = {k: json.loads((old / f'data/{k}.json').read_text()) for k in ('cases', 'sources')}
    rows = [dict(id=k, duration=d, predecessors=list(ps)) for k, d, ps in
            [('A', 2, ''), ('B', 3, 'A'), ('C', 5, 'A'), ('D', 1, 'BC')]]
    item = teaching_course(index, card, topic='并行路径', question_ref=card['sub_question_ids'][0],
                           sources=[dict(id='table', source_id='demo-bank', page=4)], activities=rows,
                           steps=[dict(id='end', title='汇合', explain='等待两个紧前。', source='table',
                                       action='reveal-metric', target='D.EF', op='forward')])
    card['graph_courses'] = [item]
    action = item['qp_visual']['steps'][0]
    action['op'] = 'backward'
    broken = pack('broken', redo_from=old, redo_methods=[card['id']])
    assert (broken / 'data/methods.json').read_bytes() == (old / 'data/methods.json').read_bytes()
    findings = json.loads((broken / 'reports/quality-report.json').read_text())['cases']['findings']
    assert any(f['code'] == 'METHOD_GRAPH_COURSES_DROPPED' and f['reason'] == 'REF' for f in findings)
    action['op'] = 'forward'
    result = pack('retry', redo_from=broken, redo_methods=[card['id']])
    assert json.loads((result / 'data/methods.json').read_text()) == payload['methods']
    card['formula'] += 'drift'
    with pytest.raises(ContractError, match='非重做字段'):
        pack('drift', redo_from=old, redo_methods=[card['id']])


GOLDEN = [
    'aa5c8710c9174a4910c80408e50f001e3397c948231a09dbd5c3ea466a691f96',
    'c865c2e03b6011378df83acffbd48a731462c266b7bb9e26b7c01215e207b1a9',
    '1ddcd2ecb73ab81b9ba6f4daf983527daac831633392cd204508373ed688f2fc',
]
