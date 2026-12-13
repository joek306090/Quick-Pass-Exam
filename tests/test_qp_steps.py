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
    assert pinned['qp_steps.py'] == 'f05474120c0c73e029e011fc83f5ece029b604cee768edc64a0e2b5e0e32c5d9'
    assert pinned['schema/qp-steps-v1.schema.json'] == '5231992eb6a954d7949c083e92dc27a8d098dc08e125e73fac84a0d3d7fc7608'
    for item in record['files']:
        assert hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest() == item['sha256']
    for vector in json.loads((FIXTURES / 'basis-hash.json').read_text())['cases']:
        assert qp.basis_hash(vector['web']['method'], vector['web']['formulas_section']) == vector['expected']
        assert qp.basis_hash(vector['skill']['title'], vector['skill']['formula']) == vector['expected']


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
        assert prefix + 'references/payback.json' in z.namelist()
        assert prefix + 'schema/qp-steps-v1.schema.json' in z.namelist()
        z.extractall(dest)
    app = dest / prefix
    probe = tmp_path / 'probe.py'
    probe.write_text('import sys,json\nsys.path.insert(0,sys.argv[1])\nfrom qp_steps import validate\n'
                     'from case_contract import validate_cases_methods\n'
                     'data=json.load(open(sys.argv[2]))\nassert validate(data)[0]\n'
                     'import qp_visual\nm=json.load(open(sys.argv[1]+"/references/payback.json", encoding="utf-8"))\n'
                     'assert validate(m["qp_steps"])[0]\nqp_visual._validate(m["qp_visual"],m["qp_steps"])\n')
    input_file = tmp_path / 'block.json'
    input_file.write_text(json.dumps(block()))
    result = subprocess.run([sys.executable, '-I', '-S', str(probe), str(app), str(input_file)],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
