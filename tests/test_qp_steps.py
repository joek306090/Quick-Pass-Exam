"""Shared A1 corpus, optional-field degradation and standalone release checks."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qp_steps as qp
from case_contract import validate_cases_methods

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/fixtures/qp_steps'
CASES = [p for p in sorted(FIXTURES.glob('*.json')) if p.stem != 'basis-hash']


def method(block=None) -> dict:
    result = dict(id='m1', title='PERT三点估算', type='calculation', applicability='三点估算',
                  formula='TE=(O+4*M+P)/6', substitution='', units='天', steps=['期望工期'],
                  pitfalls=[], answer_structure='', case_basis=[], sub_question_ids=[],
                  concept_ids=[], evidence_ids=[])
    if block is not None:
        result['qp_steps'] = copy.deepcopy(block)
    return result


def block():
    result = json.loads((FIXTURES / 'valid-pert.json').read_text())['block']
    result['provenance']['basis_hash'] = qp.basis_hash(method()['title'], method()['formula'])
    return result


def check(m):
    return validate_cases_methods([], [m], sources=[], concepts=[], evidence=[], question_ids=set())


@pytest.mark.parametrize('path', CASES, ids=lambda p: p.stem)
def test_shared_corpus(path):
    data = json.loads(path.read_text())
    ok, errors = qp.validate(data['block'])
    assert ok is data['expected']['valid'], errors
    if ok:
        for run in data['expected']['runs']:
            actual = qp.evaluate(data['block'], run['inputs'], run['choices'])
            assert len(actual) == len(run['steps'])
            for step, expected in zip(actual, run['steps']):
                assert step['id'] == expected['id']
                if 'value' in expected:
                    assert step['value'] == pytest.approx(expected['value'])
                assert step['verdicts'] == expected['verdicts']
                if 'show' in expected:
                    assert step['show'] == expected['show']
    else:
        assert errors[0].startswith(data['expected']['error_code'] + ':')


def test_hash_vectors_and_upstream_bytes():
    record = json.loads((ROOT / 'qp-steps-source.json').read_text())
    assert record['contract'] == 'qp-steps-v1'
    assert record['revision'] == 'content-addressed-sha256'
    assert 'repository' not in record and 'commit' not in record
    pinned = {item['path']: item['sha256'] for item in record['files']}
    assert pinned['qp_steps.py'] == '0b5f89a93d5353416549d144e6faeca19e8263d99ccbf60ea379cad4f4688658'
    assert pinned['schema/qp-steps-v1.schema.json'] == 'ec7a057beb66ac47727684f710907ac4abc43a51f67aa9767dae60bc90837bcd'
    for item in record['files']:
        assert hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest() == item['sha256']
    for vector in json.loads((FIXTURES / 'basis-hash.json').read_text())['cases']:
        assert qp.basis_hash(vector['web']['method'], vector['web']['formulas_section']) == vector['expected']
        assert qp.basis_hash(vector['skill']['title'], vector['skill']['formula']) == vector['expected']


@pytest.mark.parametrize('ev,expected,progress,cost', [
    (80, [-20, -20, .8, .8], '进度落后', '成本超支'),
    (100, [0, 0, 1, 1], '进度符合计划', '成本与挣值相等'),
    (120, [20, 20, 1.2, 1.2], '进度超前', '成本节约'),
])
def test_earned_value(ev, expected, progress, cost):
    import qp_visual
    card = method() | dict(title='挣值判读', formula='SV=EV-PV，CV=EV-AC，SPI=EV/PV，CPI=EV/AC', units='元')
    card.update(qp_visual.earned_value(card, pv=100, ev=ev, ac=100, unit='元', generated_at='2026-01-01T00:00:00Z'))
    _, saved, report = check(card)
    assert saved == [card] and report['findings'] == check(method(block()))[2]['findings']
    results = qp.evaluate(saved[0]['qp_steps'])
    assert [r['value'] for r in results] == expected
    for r, meaning in zip(results, [progress, cost] * 2):
        assert r['title'].endswith('？') and '预测' in r['explain']
        assert len(r['verdicts']) == 1 and meaning in r['verdicts'][0]


def test_earned_value_golden_and_zero_denominators():
    import qp_visual
    m = json.loads((ROOT / 'references/earned-value.json').read_text())
    fields = qp_visual.earned_value(m, pv=100, ev=120, ac=150, unit='元', generated_at='2026-01-01T00:00:00Z')
    assert fields == {k: m[k] for k in ('qp_steps', 'qp_visual')}
    card = method() | m
    assert validate_cases_methods([], [card], sources=[], concepts=[], evidence=[], question_ids={'demoQ'})[1] == [card]
    for key, index, expected in [('pv', 2, [120, -30, None, .8]), ('ac', 3, [20, 120, 1.2, None])]:
        rows = qp.evaluate(m['qp_steps'], {key: 0})
        assert [r['value'] for r in rows] == expected
        assert rows[index]['verdicts'] == [f'无法计算：分母 {key.upper()} 为零']
    m['qp_steps']['inputs'][0]['unit'] = '万元'
    assert not qp.validate(m['qp_steps'])[0]


@pytest.mark.parametrize('damage,reason', [
    (lambda v: v['scene'].update(unit='万元'), 'UNIT'),
    (lambda v: v['scene'].update(bars=['ev', 'pv', 'ev']), 'REF'),
    (lambda v: v['steps'][0]['other'].update(ref='ac'), 'EXPRESSION'),
    (lambda v: v['steps'][0].update(action='draw'), 'ACTION'),
    (lambda v: v['steps'][2]['end'].update(value=1), 'FIELDS'),
    (lambda v: v['steps'].pop(), 'COUNT'),
    (lambda v: v.update(basis_hash='0'*64), 'STALE'),
])
def test_bars_retry(damage, reason):
    card = method() | json.loads((ROOT / 'references/earned-value.json').read_text())
    other = method(block())
    damaged = copy.deepcopy(card)
    damage(damaged['qp_visual'])
    def pack(m):
        return validate_cases_methods([], [m, other], sources=[], concepts=[], evidence=[], question_ids={'demoQ'})
    _, saved, report = pack(damaged)
    assert saved == [{k: v for k, v in card.items() if k != 'qp_visual'}, other]
    assert any(x['id'] == card['id'] and x.get('reason') == reason for x in report['findings'])
    saved[0]['qp_visual'] = card['qp_visual']
    assert pack(saved[0])[1] == [card, other]


def test_teaching_decisions_keep_ties_and_follow_the_inputs():
    from case_contract import CaseContractError, teaching_steps

    card = method() | dict(question_ids=['stock'], title='库存最少的仓库', formula='库存减两仓最小值')
    inputs: list[dict] = [dict(id=k, label='来源：盘点表' + k + '仓', example=n) for k, n in [('east', 2), ('west', 4)]]
    steps: list[dict] = [dict(id='low', title='比较库存', expr='min(east,west)', explain='来源：盘点表，同日两仓取小。')]
    for item in inputs:
        key = item['id']
        steps.append(dict(id=key+'Gap', title=key+'仓差距', expr=key+'-low',
                          explain='含义：与最小值之差为零则入选，并列都保留。',
                          verdicts=[dict(test='=0', text=key+'入选'), dict(test='>0', text='排除')]))

    def build():
        return teaching_steps(card, inputs=inputs, steps=steps, generated_at='2026-01-01T00:00:00Z')

    def winners(west):
        return [s['verdicts'][0] for s in qp.evaluate(build(), {'west': west})[1:]]

    assert winners(4) == ['east入选', '排除']
    assert winners(2) == ['east入选', 'west入选']
    assert winners(1) == ['排除', 'west入选']
    for target, key, bad in [(inputs[0], 'label', '库存'), (steps[0], 'explain', '读表'),
                             (steps[-1], 'expr', '2'), (steps[-1], 'explain', '含义：选择乙'),
                             (steps[-1], 'verdicts', [dict(test='<0', text='不可能命中')])]:
        original = target[key]
        target[key] = bad
        with pytest.raises(CaseContractError):
            build()
        target[key] = original


def test_partial_bars():
    import qp_visual as v
    card = json.loads((ROOT / 'tests/partial-bars.json').read_text())
    block = card['qp_steps']
    assert v.partial_bars(block, ['d', 'f']) == card['qp_visual']
    findings = []
    v.check_card(card, findings)
    assert not findings and 'qp_visual' in card
    for indices, results in [([0], []), ([2, 3], [2]), ([], [0])]:
        bad = copy.deepcopy(card)
        for i in indices:
            bad['qp_steps']['inputs'][i]['unit'] = '元'
        for i in results:
            bad['qp_steps']['steps'][i]['unit'] = '元'
        bad['qp_visual']['basis_hash'] = v.basis_hash(bad['qp_steps'])
        findings = []
        v.check_card(bad, findings)
        assert findings[0]['reason'] == 'UNIT' and 'qp_visual' not in bad
    evm = json.loads((ROOT / 'references/earned-value.json').read_text())
    assert v.partial_bars(evm['qp_steps'], ['spi'])['steps'][0]['action'] == 'ratio'


def test_redo_method_keeps_package_and_rejects_drift(tmp_path):
    import shutil
    import qp_visual
    from generator import generate_package, ContractError
    src = tmp_path / 'src'
    shutil.copytree(ROOT / 'examples', src)
    path = src / 'agent-content.json'

    def pack(name, **kwargs):
        return generate_package(path, tmp_path / name, profile_name='ruankao-xitixiangmu', agent_content=True, **kwargs)

    old = pack('old')
    payload = json.loads(path.read_text())
    m = payload['methods'][0]

    # An old formula remains readable but cannot be signed off as a new lesson.
    m['qp_steps'] = block()
    m['qp_steps']['method'] = m['title']
    m['qp_steps']['provenance'].update(source_questions=m['question_ids'],
                                       basis_hash=qp.basis_hash(m['title'], m['formula']))
    path.write_text(json.dumps(payload))
    legacy = pack('legacy')
    findings = json.loads((legacy / 'reports/quality-report.json').read_text())['cases']['findings']
    assert any(f['code'] == 'METHOD_TEACHING_REVIEW' and f['id'] == m['id'] for f in findings)
    with pytest.raises(ContractError, match='分步教学不完整'):
        pack('incomplete', redo_from=old, redo_methods=[m['id']])
    assert not (tmp_path / 'incomplete').exists()

    m['formula'] = 'SV=EV-PV，CV=EV-AC，SPI=EV/PV，CPI=EV/AC'
    m.update(qp_visual.earned_value(m, pv=100, ev=120, ac=150, generated_at='2026-01-01T00:00:00Z'))
    path.write_text(json.dumps(payload))
    new = pack('new', redo_from=old, redo_methods=[m['id']])
    assert json.loads((new / 'data/methods.json').read_text())[0]['qp_visual'] == m['qp_visual']
    sample = json.loads((ROOT / 'tests/partial-bars.json').read_text())
    m.pop('qp_visual')
    m['qp_steps'] = sample['qp_steps']
    m['qp_steps']['method'] = m['title']
    m['qp_steps']['provenance'].update(source_questions=m['question_ids'],
                                       basis_hash=qp.basis_hash(m['title'], m['formula']))
    for name, reason in [('omitted', 'REDO_OMITTED'), ('stale', 'STALE')]:
        if name == 'stale':
            m['qp_visual'] = sample['qp_visual']
        path.write_text(json.dumps(payload))
        redo = pack(name, redo_from=new, redo_methods=[m['id']])
        report = json.loads((redo / 'reports/quality-report.json').read_text())['cases']
        assert report['status'] == 'review_required'
        assert [f['reason'] for f in report['findings'] if f['id'] == m['id'] and
                f['code'] == 'METHOD_QP_VISUAL_DROPPED'] == [reason]
    for file in (old / 'data').iterdir():
        if file.name != 'methods.json':
            assert file.read_bytes() == (new / 'data' / file.name).read_bytes()
    with pytest.raises(ContractError, match='重做 ID'):
        pack('unknown', redo_from=old, redo_methods=['unknown'])
    with pytest.raises(ContractError, match='原包内'):
        pack('old/subdir', redo_from=old, redo_methods=[m['id']])
    m['title'] += '其他变更'
    path.write_text(json.dumps(payload))
    with pytest.raises(ContractError, match='非重做字段'):
        pack('bad', redo_from=old, redo_methods=[m['id']])
    assert not (tmp_path / 'bad').exists()


def test_payback_golden():
    import qp_visual
    m = json.loads((ROOT / 'references/payback.json').read_text())
    original = method() | m
    assert validate_cases_methods([], [original], sources=[], concepts=[], evidence=[],
                                  question_ids={'demoQ'})[1] == [original]
    assert qp_visual.payback(original, [-120, 45.25, 80], last_year=2, generated_at='2026-01-01T00:00:00Z',
                             convention='year_end', evidence='合成题干：各年末收付', unit='元') == {
        k: m[k] for k in ('qp_steps', 'qp_visual', 'qp_convention_basis')}
    b = m['qp_steps']
    assert qp_visual.basis_hash(b) == m['qp_visual']['basis_hash']
    assert qp.evaluate(b)[-1]['conclusion']['payback'] == 2
    assert qp.evaluate(b, {'cf1': 120})[0]['conclusion']['tag'] == 'exact'


@pytest.mark.parametrize('damage,reason', [
    (lambda v: v['steps'][0]['change'].update(ref='missing'), 'REF'),
    (lambda v: v['steps'][1]['start'].update(cell='year0.balance'), 'CELL'),
    (lambda v: v['steps'][0].update(hint='{remaining}'), 'TEXT'),
    (lambda v: v['steps'][0].update(hint='<script>'), 'TEXT'),
    (lambda v: v['steps'].pop(), 'COUNT'),
    (lambda v: v.update(basis_hash='0'*64), 'STALE'),
    (lambda v: v.update(layout={}), 'FIELDS'),
])
def test_visual_failure_is_local_and_retryable(damage, reason):
    card = method() | json.loads((ROOT / 'references/payback.json').read_text())
    other = method(block())
    damaged = copy.deepcopy(card)
    damage(damaged['qp_visual'])
    def pack(m):
        return validate_cases_methods([], [m, other], sources=[], concepts=[], evidence=[], question_ids={'demoQ'})
    _, saved, report = pack(damaged)
    assert saved == [{k: v for k, v in card.items() if k != 'qp_visual'}, other]
    assert any(x['id'] == card['id'] and x.get('reason') == reason for x in report['findings'])
    damaged['qp_visual'] = card['qp_visual']
    assert pack(damaged)[1] == [card, other]
    other['qp_visual'] = card['qp_visual']
    assert 'qp_visual' not in check(other)[1][0]


@pytest.mark.parametrize('damage', [lambda s: s.pop('convention'), lambda s: s.update(convention='unknown'),
                                    lambda s: s['flows'].reverse(), lambda s: s.pop('initial'),
                                    lambda s: s['templates'].update(exact='第 {wrong} 年'),
                                    lambda s: s['templates'].update(after='第3年已回收')])
def test_invalid_scope_keeps_body_not_an_unscoped_calculator(damage):
    import qp_visual
    m = method()
    m.update(qp_visual.payback(m, [-30, 20, 40], last_year=2, generated_at='2026-01-01T00:00:00Z'))
    damage(m['qp_steps']['qp_method_scope'])
    _, saved, report = check(m)
    assert saved[0]['formula'] == m['formula']
    assert 'qp_steps' not in saved[0] and 'qp_visual' not in saved[0]
    assert any(f['code'] == 'METHOD_QP_STEPS_DROPPED' for f in report['findings'])


def test_duplicate_visual_key_does_not_silently_keep_last_value(tmp_path):
    from generator import _load_json
    from qp_visual import checked_pairs
    path = tmp_path / 'card.json'
    raw = (ROOT / 'references/payback.json').read_text()
    path.write_text(raw.replace('"version": 1', '"version": 9, "version": 1'))
    m = method() | _load_json(path, object_pairs_hook=checked_pairs)
    _, saved, report = validate_cases_methods([], [m], sources=[], concepts=[], evidence=[], question_ids={'demoQ'})
    assert 'qp_visual' not in saved[0] and saved[0]['qp_steps'] == m['qp_steps']
    assert any(x.get('reason') == 'DUPLICATE_KEY' for x in report['findings'])


def test_payback_assumption_and_post_crossing_years():
    import qp_visual
    m = method() | dict(title='何时回收？', formula='累计净额逐年相加')
    kwargs: dict = dict(last_year=4, generated_at='2026-01-01T00:00:00Z')
    with pytest.raises(ValueError, match='COUNT'):
        qp_visual.payback(m, [-50, 50], **kwargs)
    m.update(qp_visual.payback(m, [-50, 50, 0, -30, 60], **kwargs))
    _, saved, report = check(m)
    assert saved == [m] and len(m['qp_visual']['scene']['periods']) == 5
    assert any(f.get('reason') == '按年末收付（演示约定）' for f in report['findings'])
    steps = qp.evaluate(m['qp_steps'])
    assert [s['id'] for s in steps if 'conclusion' in s] == ['s1']
    assert qp.evaluate(m['qp_steps'], {'cf0': -500})[-1]['conclusion']['tag'] == 'unrecovered'
    m.update(qp_visual.payback(m, [-50, 100, 0, -30, 60], convention='uniform_within_period',
                               evidence='题干：均匀收付', **kwargs))
    assert qp.evaluate(check(m)[1][0]['qp_steps'])[0]['conclusion']['payback'] == 0.5


def test_optional_valid_and_absent_fields_do_not_change_input():
    original = method(block())
    before = copy.deepcopy(original)
    _, methods, report = check(original)
    assert methods == [before] and original == before
    assert not any(x['code'] == 'METHOD_QP_STEPS_DROPPED' for x in report['findings'])
    assert 'qp_steps' not in check(method())[1][0]


@pytest.mark.parametrize('change', [
    lambda m: m.update(formula='different formula'),
    lambda m: m.update(title='different title'),
    lambda m: m.update(type='answering'),
    lambda m: m['qp_steps']['steps'][0].update(expr='1/0'),
    lambda m: m.update(qp_steps=None),
    lambda m: m.update(formula=''),
    lambda m: m.update(formula=' \n\t'),
    lambda m: m.update(formula='## split\nformula'),
])
def test_invalid_or_stale_block_drops_only_field(change):
    original = method(block())
    change(original)
    if original['formula'].strip() in ('', '## split\nformula'):
        original['qp_steps']['provenance']['basis_hash'] = qp.basis_hash(original['title'], original['formula'])
    before = copy.deepcopy(original)
    _, methods, report = check(original)
    assert methods[0] == {k: v for k, v in before.items() if k != 'qp_steps'}
    assert original == before
    assert any(x['code'] == 'METHOD_QP_STEPS_DROPPED' for x in report['findings'])


@pytest.mark.parametrize('layout,prefix', [('workbuddy', ''), ('generic', 'quick-pass-exam/'), ('source', 'quick-pass-exam/')])
def test_release_unpacks_and_validates_without_site_packages(tmp_path, layout, prefix):
    from tools.build_snapshot import build
    archive = tmp_path / (layout + '.zip')
    build(archive, layout=layout)
    dest = tmp_path / 'unpacked'
    with zipfile.ZipFile(archive) as z:
        assert prefix + 'qp_steps.py' in z.namelist()
        assert prefix + 'qp_visual.py' in z.namelist()
        assert prefix + 'qp_lesson.py' in z.namelist()
        assert prefix + 'qp_graph_courses.py' in z.namelist()
        for module in ('qp_trace.py', 'qp_plane.py', 'qp_shortest.py'):
            assert prefix + module in z.namelist()
        assert prefix + 'qp_decision.py' in z.namelist()
        assert prefix + 'references/aoa-contrast.json' in z.namelist()
        assert prefix + 'references/payback.json' in z.namelist()
        assert prefix + 'references/earned-value.json' in z.namelist()
        assert prefix + 'schema/qp-steps-v1.schema.json' in z.namelist()
        z.extractall(dest)
    app = dest / prefix
    probe = tmp_path / 'probe.py'
    probe.write_text('import sys,json\nsys.path.insert(0,sys.argv[1])\nfrom qp_steps import validate\n'
                     'from case_contract import validate_cases_methods\n'
                     'data=json.load(open(sys.argv[2]))\nassert validate(data)[0]\n'
                     'import qp_visual\n'
                     'e=json.load(open(sys.argv[1]+"/references/matrix.json", encoding="utf-8"))\n'
                     'm=qp_visual.minimax_regret(e["method"], **e["args"])\n'
                     'assert m==e["expected"]\nqp_visual._validate(m["qp_visual"],m["qp_steps"])\n'
                     'for name in ("payback", "earned-value"):\n'
                     ' m=json.load(open(sys.argv[1]+"/references/"+name+".json", encoding="utf-8"))\n'
                     ' assert validate(m["qp_steps"])[0]\n qp_visual._validate(m["qp_visual"],m["qp_steps"])\n')
    input_file = tmp_path / 'block.json'
    input_file.write_text(json.dumps(block()))
    result = subprocess.run([sys.executable, '-I', '-S', str(probe), str(app), str(input_file)],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
