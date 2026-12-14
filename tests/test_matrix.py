import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qp_visual import minimax_regret, check_card, basis_hash, _validate
from qp_steps import evaluate
from case_contract import teaching_gaps


def test_matrix():
    example = json.loads((ROOT/'references/matrix.json').read_text())
    card = example['method']
    card.update(minimax_regret(card, **example['args']))
    assert {k: card[k] for k in example['expected']} == example['expected']
    assert not teaching_gaps(card, checked_overlay=True)
    block = card['qp_steps']
    _validate(card['qp_visual'], block)
    assert [s['value'] for s in evaluate(block)] == [9, 8, 0, 6, 6, 6, 0, 6, 6]
    assert evaluate(block, {'x01': 7})[-1]['value'] == 1


def test_reader_golden():
    if not os.getenv('QP_READER_DIR'):
        pytest.skip('requires a reader checkout')
    reader = Path(os.environ['QP_READER_DIR']).resolve()
    assert (reader/'qp_matrix.py').read_bytes() == (ROOT/'qp_matrix.py').read_bytes()
    raw = (reader.parent/'tests/fixtures/qp_visual/matrix.json').read_bytes()
    method = json.loads(raw)
    scene = method.pop('qp_visual')['scene']
    block = method.pop('qp_steps')
    width = len(scene['columns'])
    values = [item['example'] for item in block['inputs']]
    result: dict = minimax_regret(method, rows=scene['rows'], columns=scene['columns'],
                            values=[values[i:i+width] for i in range(0, len(values), width)],
                            direction=scene['direction'], unit=scene['unit'],
                            source=block['steps'][0]['explain'].split('。')[0] + '。',
                            generated_at=block['provenance']['generated_at'])
    # Only the comparison copy carries the reader's producer identity.
    assert result['qp_steps']['provenance']['generator'] == 'skill'
    result['qp_steps']['provenance']['generator'] = block['provenance']['generator']
    result['qp_visual']['basis_hash'] = basis_hash(result['qp_steps'])
    questions = method.pop('question_ids')
    method.update(formula=result['formula'], qp_steps=result['qp_steps'],
                  question_ids=questions, qp_visual=result['qp_visual'])
    assert (json.dumps(method, ensure_ascii=False, indent=2) + '\n').encode() == raw


@pytest.mark.parametrize('index,field,value,code', [
    (4, 'target', 'regret.west.peak', 'CELL'),
    (4, 'scope', dict(axis='row', id='east'), 'SCOPE'),
    (-1, 'expr', 'max(w0,w1)', 'EXPRESSION'),
])
def test_cost_and_binding_errors(index, field, value, code):
    example = json.loads((ROOT/'references/matrix.json').read_text())
    args = dict(example['args'], direction='lower-is-better', values=[[2, 9], [7, 8]])
    card: dict = dict(id='cost', **minimax_regret(example['method'], **args))
    block, visual = card['qp_steps'], card['qp_visual']
    _validate(visual, block)
    assert [s['value'] for s in evaluate(block)] == [2, 8, 0, 1, 1, 5, 0, 5, 1]
    (block if field == 'expr' else visual)['steps'][index][field] = value
    visual['basis_hash'] = basis_hash(block)
    findings = []
    check_card(card, findings)
    assert findings[0]['reason'] == code


@pytest.mark.parametrize('field,value,reason', [
    ('direction', 'unknown', 'DIRECTION'), ('unit', '<script>', 'TEXT'),
    ('reveal_step', 'best0', 'REVEAL'), ('onclick', 'run()', 'FIELDS'),
])
def test_matrix_fallback(field, value, reason):
    card = json.loads((ROOT/'references/matrix.json').read_text())['expected']
    card['id'] = 'another'
    card['qp_visual']['scene'][field] = value
    block = card['qp_steps']
    findings = []
    check_card(card, findings)
    assert card['qp_steps'] is block and 'qp_visual' not in card
    assert findings[0]['reason'] == reason
