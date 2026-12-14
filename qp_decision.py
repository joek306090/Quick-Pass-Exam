"""Strict lesson input and action vocabulary for schedule-correction decisions."""
import math

from qp_visual import _label, _object, _require

OPTIONS = frozenset(('fast-track', 'rebalance', 'crash', 'experienced', 'scope-change', 'improve-method',
                     'blind-resources', 'reset-baseline', 'change-measurement'))
FACTS = frozenset(('overlap-safe', 'float-available', 'skills-match', 'critical-compressible',
                   'budget-approved', 'expert-available', 'change-approved', 'method-validated'))


def validate_data(data, sources):
    _object(data, 'decision', 'scenario metric_question_id metrics calculation_notes facts options')
    _label(data['scenario'], 'scenario', 500)
    _label(data['metric_question_id'], 'metric_question_id', 128)
    _object(data['calculation_notes'], 'calculation_notes', 'ev pv ac')
    for text in data['calculation_notes'].values():
        _label(text, 'calculation_notes', 240)
    metrics, facts = data['metrics'], data['facts']
    _require(isinstance(metrics, dict) and not getattr(metrics, 'duplicate', False)
             and metrics.keys() <= {'ev', 'pv', 'ac'}, 'metrics', 'FIELDS')
    for row in metrics.values():
        _object(row, 'metric', 'day scope unit value')
        _require(type(row['day']) is int and 1 <= row['day'] <= 100000, 'day')
        _label(row['scope'], 'scope', 64)
        _label(row['unit'], 'unit', 16)
        value = row['value']
        _require(type(value) in (int, float) and 0 <= value <= 10**15 and math.isfinite(value), 'value')
    _require(isinstance(facts, dict) and not getattr(facts, 'duplicate', False) and facts.keys() <= FACTS
             and all(v in ('yes', 'no', 'unknown') for v in facts.values()), 'facts', 'ENUM')
    rows = data['options']
    _require(isinstance(rows, list) and len(rows) == len(OPTIONS), 'options', 'COVERAGE')
    seen = set()
    for option in rows:
        _object(option, 'option', 'id title condition cost source')
        ident = option['id']
        _require(isinstance(ident, str) and ident in OPTIONS and ident not in seen, 'option.id', 'ENUM')
        seen.add(ident)
        _require(option['source'] in ('answer', 'control', 'changes', 'evm')
                 and option['source'] in sources, 'option.source', 'SOURCE')
        for field, limit in (('title', 60), ('condition', 240), ('cost', 240)):
            _label(option[field], field, limit)


def sequence(data):
    return [('scenario', 'all'), ('metrics', 'all'),
            *(('option', row['id']) for row in data['options']), ('conclusion', 'all')]


def validate_scene(scene, steps, lesson):
    _object(scene, 'scene', 'type')
    data = lesson['decision']
    validate_data(data, {r['id'] for r in lesson['sources']})
    targets = sequence(data)
    _require(isinstance(steps, list) and len(targets) == len(steps) == len(lesson['steps']), 'steps', 'COUNT')
    for step, text, expected in zip(steps, lesson['steps'], targets):
        _object(step, 'step', 'step action target')
        _require(step['step'] == text['id'], 'step', 'REF')
        _require((step['action'], step['target']) == expected, 'step', 'ACTION')


def teaching_decision(index, method, *, sub_question_id, sources, steps, decision):
    from qp_lesson import lesson_basis, validate_visual
    lesson = dict(sub_question_id=sub_question_id, sources=sources, steps=steps, decision=decision)
    basis = dict(kind='lesson', hash=lesson_basis(index, method, lesson))
    targets = sequence(decision)
    actions = [dict(step=s['id'], action=a, target=t) for s, (a, t) in zip(steps, targets)]
    visual = dict(version=2, scene=dict(type='decision'), steps=actions, basis=basis)
    validate_visual(visual, lesson, basis['hash'])
    return dict(lesson=lesson, qp_visual=visual)
