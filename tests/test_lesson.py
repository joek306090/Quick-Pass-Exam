import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator import ContractError, generate_package
import qp_lesson as lesson


def golden():
    return json.loads((ROOT / 'references/aoa-contrast.json').read_text())


def test_shared_aoa():
    sample = golden()
    visual = sample['qp_visual']
    lesson.validate_visual(visual, sample['lesson'], lesson.digest(sample['lesson']))
    visual['scene']['edges'].pop(2)
    with pytest.raises(lesson.Invalid, match='MISSING_PREDECESSOR'):
        lesson.validate_visual(visual, sample['lesson'], visual['basis']['hash'])


@pytest.mark.parametrize('reason', ['STALE', 'NOT_VISIBLE', 'ACTION', 'DUMMY_DURATION', 'MODE'])
def test_invalid_visual(reason):
    sample = golden()
    v = sample['qp_visual']
    if reason == 'STALE':
        v['basis']['hash'] = '0' * 64
    elif reason == 'NOT_VISIBLE':
        v['steps'][0].update(action='add-edge', target='A')
    elif reason == 'ACTION':
        v['steps'][0]['action'] = 'reveal-metric'
    elif reason == 'DUMMY_DURATION':
        v['scene']['edges'][2]['duration'] = 1
    else:
        v['scene']['mode'] = 'activity-on-node'
    with pytest.raises(lesson.Invalid, match=reason):
        lesson.validate_visual(v, sample['lesson'], lesson.digest(sample['lesson']))


def test_answering_redo(tmp_path):
    src = tmp_path / 'src'
    shutil.copytree(ROOT / 'examples/cases', src)
    path = src / 'agent-content-cases.json'
    payload = json.loads(path.read_text())
    card = payload['methods'][1]

    def pack(name, **kwargs):
        path.write_text(json.dumps(payload))
        return generate_package(path, tmp_path / name, profile_name='ruankao-xitixiangmu',
                                agent_content=True, **kwargs)

    old = pack('old')
    index = {k: json.loads((old / f'data/{k}.json').read_text()) for k in ('cases', 'sources', 'methods')}
    redo = dict(redo_from=old, redo_methods=[card['id']])
    args = dict(sub_question_id=card['sub_question_ids'][0], table_page=2, answer_page=2)
    card.update(lesson.teaching_lesson(index, card, **args, steps=[dict(
        id='s1', title='定位问题', explain='客户口头提出变更，但项目经理还没有记录，所以先指出缺少记录。', source='table')]))
    new = pack('answer', **redo)
    assert json.loads((new / 'data/methods.json').read_text()) == payload['methods']
    sample = golden()
    scene = sample['qp_visual']['scene']
    frames = [dict(s, action=a['action'], target=a['target'])
              for s, a in zip(sample['lesson']['steps'], sample['qp_visual']['steps'])]
    card.update(lesson.teaching_lesson(index, card, **args, steps=frames, activities=sample['lesson']['activities'],
                                       nodes=scene['nodes'], edges=scene['edges']))
    new = pack('drawing', **redo)
    assert json.loads((new / 'data/methods.json').read_text()) == payload['methods']
    card['formula'] += 'drift'
    with pytest.raises(ContractError, match='非重做字段'):
        pack('changed', **redo)
    card['formula'] = ''
    card['qp_visual']['scene']['edges'].pop(2)
    broken = pack('missing-edge', **redo)
    saved = json.loads((broken / 'data/methods.json').read_text())
    assert saved[1] == {k: v for k, v in card.items() if k != 'qp_visual'}
    assert saved[::2] == index['methods'][::2]
    report = json.loads((broken / 'reports/quality-report.json').read_text())
    assert any(f.get('reason') == 'MISSING_PREDECESSOR' for f in report['cases']['findings'])
    card['lesson']['sources'][0]['page'] = 1
    broken = pack('wrong-page', **redo)
    assert json.loads((broken / 'data/methods.json').read_text()) == index['methods']
    report = json.loads((broken / 'reports/quality-report.json').read_text())
    assert dict(id=card['id'], code='METHOD_LESSON_DROPPED', field='page', reason='SOURCE') in report['cases']['findings']
    card['lesson']['sources'][0]['page'] = 2
    card['lesson']['steps'][0]['explain'] = '<script>bad()</script>'
    broken = pack('markup', **redo)
    assert json.loads((broken / 'data/methods.json').read_text()) == index['methods']


def test_legacy_redo_cannot_remove_existing_paper_review(tmp_path):
    src = tmp_path / 'src'
    shutil.copytree(ROOT / 'examples/cases', src)
    path = src / 'agent-content-cases.json'
    payload = json.loads(path.read_text())
    options: dict = dict(profile_name='ruankao-xitixiangmu', agent_content=True)
    old = generate_package(path, tmp_path / 'old', **options)
    payload['method_coverage'].pop('source_review')
    path.write_text(json.dumps(payload))
    options.update(redo_from=old, redo_methods=['demo-answer'])
    with pytest.raises(ContractError, match='非目标内容'):
        generate_package(path, tmp_path / 'removed', **options)

    # Reproduce the two historical records that predate paper review.
    manifest = json.loads((old / 'manifest.json').read_text())
    for name in ('data/method-coverage.json', 'reports/method-coverage.json'):
        data = json.loads((old / name).read_text())
        data.pop('source_review')
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode()
        (old / name).write_bytes(raw)
        manifest['files'][name] = hashlib.sha256(raw).hexdigest()
    (old / 'manifest.json').write_text(json.dumps(manifest))
    new = generate_package(path, tmp_path / 'limited', **options)
    assert json.loads((new / 'manifest.json').read_text())['method_coverage_status'] == 'limited'
    report = json.loads((new / 'reports/quality-report.json').read_text())
    assert any(f.get('reason') == 'MISSING' for f in report['cases']['findings'])
