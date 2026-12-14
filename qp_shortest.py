"""Bounded Dijkstra trace for directed teaching diagrams, not a CPM network."""
from qp_visual import _label, _object, _require
from qp_lesson import _ids, digest


def solve(scene):
    _object(scene, 'scene', 'type mode layout nodes edges start candidates unit')
    _require((scene['type'], scene['mode'], scene['layout']) == ('node-link', 'directed-weighted', 'grid'), 'scene', 'MODE')
    _label(scene['unit'], 'unit', 8)
    nodes = _ids(scene['nodes'], 'nodes', 12)
    cells = set()
    for n in nodes.values():
        _object(n, 'node', 'id x y')
        cell = n['x'], n['y']
        _require(all(type(v) is int and 0 <= v <= 9 for v in cell) and cell not in cells, 'node', 'POSITION')
        cells.add(cell)
    start, candidates, edges = scene['start'], scene['candidates'], scene['edges']
    _require(isinstance(start, str) and start in nodes and isinstance(candidates, list) and 0 < len(candidates) < len(nodes)
             and all(isinstance(n, str) and n in nodes and n != start for n in candidates)
             and len(set(candidates)) == len(candidates), 'candidates', 'REF')
    _require(isinstance(edges, list) and len(edges) <= 64, 'edges', 'COUNT')
    outgoing = {n: {} for n in nodes}
    for e in edges:
        _object(e, 'edge', 'from to weight')
        u, v, w = e['from'], e['to'], e['weight']
        _require(isinstance(u, str) and isinstance(v, str) and u in nodes and v in nodes and u != v and v not in outgoing[u], 'edge', 'REF')
        _require(type(w) is int and w <= 9999, 'weight', 'WEIGHT')
        _require(w >= 0, 'weight', 'NEGATIVE_WEIGHT')
        outgoing[u][v] = w

    distance = dict.fromkeys(nodes)
    distance[start] = 0
    parents = {n: [] for n in nodes}
    settled, events = set(), []
    while pending := [n for n in nodes if n not in settled and distance[n] is not None]:
        u = min(pending, key=distance.get)  # stable: declaration order breaks ties
        settled.add(u)
        events.append(dict(action='settle-node', node=u, value=distance[u]))
        for v, weight in outgoing[u].items():
            old, candidate = distance[v], distance[u] + weight
            update = old is None or candidate < old
            if update:
                distance[v], parents[v] = candidate, [u]
            elif candidate == old:  # zero-weight edges may tie after settlement
                parents[v].append(u)
            events.append(dict(action='relax-edge', node=v, via=u, weight=weight, old=old, candidate=candidate, update=update))

    # Enumerate simple paths only; reject oversized traces rather than dropping ties.
    visits = 0

    def paths_to(n, suffix):
        nonlocal visits
        visits += 1
        _require(visits <= 4096, 'paths', 'SIZE')
        if n == start:
            yield [n, *suffix]
        else:
            for p in parents[n]:
                if p not in suffix:
                    yield from paths_to(p, [n, *suffix])

    paths = {n: list(paths_to(n, [])) for n in candidates}
    farthest = max((distance[n] for n in candidates if distance[n] is not None), default=-1)
    winners = [n for n in candidates if distance[n] == farthest]
    events.extend(dict(action='backtrack-path', node=n) for n in candidates)
    events.append(dict(action='compare-candidates'))
    return dict(distance=distance, paths=paths, winners=winners, events=events)


def validate_trace(visual, lesson):
    scene = visual['scene']
    events = solve(scene)['events']
    for row in visual['steps']:
        _object(row, 'step', 'step action')
    _require(visual['steps'] == [dict(step=s['id'], action=e['action']) for s, e in zip(lesson['steps'], events)]
             and len(events) == len(lesson['steps']), 'steps', 'ACTION')
    _require(visual['basis']['hash'] == digest([lesson, scene]), 'basis', 'STALE')
