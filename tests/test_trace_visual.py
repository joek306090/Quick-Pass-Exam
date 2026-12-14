import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qp_trace import plane_visual, shortest_course, check_trace
from qp_visual import _compact


def cross_check(visual, data):
    if os.environ.get('QP_READER_DIR'):
        wire = _compact([visual, data])
        result = subprocess.check_output([sys.executable, '-I', '-c', '''
import sys, json
from pathlib import Path
sys.path[:0] = [sys.argv[1], str(Path(sys.argv[1]).resolve().parent)]
import qp_visual_v2, qp_visual
pair = json.load(sys.stdin)
qp_visual_v2.validate(*pair)
sys.stdout.buffer.write(qp_visual._compact(pair))
''', os.environ['QP_READER_DIR']], input=wire)
        assert result == wire


def test_shortest_rebuild_and_fallback():
    scene: dict = dict(type='node-link', mode='directed-weighted', layout='grid', unit='km',
                 nodes=[dict(id=k, x=i, y=0) for i, k in enumerate('ABC')],
                 edges=[{'from': u, 'to': v, 'weight': w} for u,v,w in [('A','B',1),('A','C',2),('B','C',3)]],
                 start='A', candidates=['C'])
    index = dict(sources=[dict(id='book', page_count=4)],
                 questions=[dict(id=q, source_id='book', source_page=3) for q in ['one','two']])
    card = dict(id='other', type='calculation', question_ids=['one','two'], qp_steps=dict(kind='trace'))
    texts = ['起点距离为零', '首次到达 B', '首次到达 C', 'B 最小且边非负', '绕行更远，不更新', '只剩 C', '沿前驱倒查', '只有一个候选站']
    lesson = dict(topic='里程', question_ref='one', sources=[dict(id='map',source_id='book',page=3)],
                  steps=[dict(id=f's{i}', title=t, explain=t, source='map') for i,t in enumerate(texts)], reveal_step='s7')
    course = shortest_course(index, card, lesson=lesson, scene=scene)
    cross_check(course['qp_visual'], lesson)
    assert course['qp_visual']['steps'][4] == dict(step='s4', action='relax-edge')
    index['questions'][1]['source_page'] = 4
    for reason in ['SOURCE','NEGATIVE_WEIGHT']:
        bad = dict(card, **course)
        findings = []
        check_trace(index, bad, findings)
        assert findings[0]['reason'] == reason and bad == card
        scene['edges'][0]['weight'] = -1


def test_plane_holdout():
    card = json.loads((Path(__file__).parent/'fixtures/plane-holdout.json').read_bytes())
    visual = card['qp_visual']
    assert plane_visual(card['qp_steps'], visual['scene'], visual['steps']) == visual
    cross_check(visual, card['qp_steps'])
    visual['steps'][0]['target'] = 'missing'
    findings = []
    check_trace({}, card, findings)
    assert findings[0]['reason'] == 'PLANE_ORDER' and 'qp_visual' not in card and 'qp_steps' in card


def test_plane_source_and_stale_basis():
    card = json.loads((Path(__file__).parent/'fixtures/plane-holdout.json').read_bytes())
    index = dict(sources=[dict(id='table', page_count=2)],
                 questions=[dict(id='q', source_id='table', source_page=1)])
    card.update(type='calculation', question_ids=['q'], case_basis=[dict(source_id='table', page=1)])
    block, v = card['qp_steps'], card['qp_visual']
    block['provenance']['source_questions'] = ['q']
    card['qp_visual'] = plane_visual(block, v['scene'], v['steps'])
    findings = []
    check_trace(index, card, findings)
    assert not findings
    card['case_basis'][0]['page'] = 2
    check_trace(index, dict(card), findings)
    assert findings[-1]['reason'] == 'SOURCE'
    block['inputs'][0]['example'] += 1
    check_trace(index, card, findings)
    assert findings[-1]['reason'] == 'STALE' and card['qp_steps'] == block
