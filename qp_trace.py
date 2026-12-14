"""Read-only trace overlays. Plane narration lives in the trace, not a second lesson."""
from qp_graph_courses import check_course_source, check_source, validate
from qp_lesson import digest
from qp_plane import validate_plane
from qp_shortest import solve
from qp_visual import Invalid, _compact, _object, _require


def _plane(visual, block):
    _object(visual, 'qp_visual', 'version basis scene steps')
    _object(visual['basis'], 'basis', 'kind hash')
    _require(type(visual['version']) is int and visual['version'] == 2, 'version', 'VERSION')
    _require(len(_compact(visual)) <= 49152, 'qp_visual', 'SIZE')
    _require(visual['basis']['kind'] == 'qp_steps' and visual['scene']['type'] == 'plane', 'scene', 'MODE')
    _require(visual['basis']['hash'] == digest(block), 'basis', 'STALE')
    validate_plane(visual['scene'], visual['steps'], block)


def plane_visual(block, scene, actions):
    visual = dict(version=2, basis=dict(kind='qp_steps', hash=digest(block)), scene=scene, steps=actions)
    _plane(visual, block)
    return visual


def shortest_course(index, method, *, lesson, scene) -> dict:
    events = solve(scene)['events']
    actions = [dict(step=s['id'], action=e['action']) for s, e in zip(lesson['steps'], events)]
    visual = dict(version=2, basis=dict(kind='directed-weighted', hash=digest([lesson, scene])),
                  scene=scene, steps=actions)
    validate(visual, lesson)
    check_course_source(index, method, lesson, visual)
    return dict(lesson=lesson, qp_visual=visual)


def check_trace(index, method, findings):
    try:
        _require(not getattr(method, 'duplicate', False), 'method', 'DUPLICATE_KEY')
        _require('qp_visual' in method, 'qp_visual', 'MISSING')
        visual = method['qp_visual']
        if 'lesson' in method:
            lesson = method['lesson']
            validate(visual, lesson)
            _require(visual['basis']['kind'] == 'directed-weighted', 'basis.kind', 'MODE')
            check_course_source(index, method, lesson, visual)
        else:
            block = method['qp_steps']
            _plane(visual, block)
            refs = block['provenance']['source_questions']
            _require(refs and method.get('case_basis'), 'page', 'SOURCE')
            for ref in refs:
                check_source(index, method, dict(question_ref=ref, sources=method['case_basis']))
        return
    except Invalid as exc:
        field, reason = exc.args
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
        field, reason = 'qp_visual', 'DECODE'
    method.pop('qp_visual', None)
    method.pop('lesson', None)
    findings.append(dict(id=method['id'], code='METHOD_QP_VISUAL_DROPPED', field=field, reason=reason))
