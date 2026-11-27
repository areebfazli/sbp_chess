"""Read-only reuse of the first audit's review protocol (judge_rubric/run_reviews.py).

- SYSTEM (rubric) and compact() are parsed out of judge_rubric/run_reviews.py with `ast`
  (never imported, so nothing runs or is byte-compiled in that folder).
- Two of the lossless migrations applied to the last packets of the first audit
  (compact_remaining.py delta encoding, compact_move_lists.py list encoding) were one-off
  module-level scripts; their logic is copied here as functions. (The third,
  repair_and_compact.py, only de-duplicated explicit_line_checks boards; those checks are
  removed from every packet here, so it had nothing to do.) Byte-for-byte parity with the
  first audit's requests was verified before the judging (build_report.json,
  encoding_parity_verified_on_old_requests); that audit's manifest is not shipped.
"""
import ast
import copy
import json

import common as c

DELTA_NOTE = ('original_pieces_except means start with chess_evidence.original.pieces and apply the listed square '
              'changes (null removes a piece). original_material_except means start with original.material and '
              'replace only the listed counts. All unlisted values stay identical. same_as refers to the named '
              'complete board in chess_evidence.')
LIST_NOTE = ('SAN move lists, requested sequences and attack-target square lists use space-separated strings; an '
             'empty string means an empty list. No moves or squares are omitted.')


def _old_source():
    return c.OLD_RUN_REVIEWS.read_text()


def system_prompt():
    tree = ast.parse(_old_source())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'SYSTEM' for t in node.targets):
            text = ast.literal_eval(node.value)
            break
    else:
        raise RuntimeError('SYSTEM not found in run_reviews.py')
    return text


def _compact_fn():
    src = _old_source()
    tree = ast.parse(src)
    seg = next(ast.get_source_segment(src, n) for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name == 'compact')
    ns = {}
    exec(compile(seg, str(c.OLD_RUN_REVIEWS), 'exec'), ns)
    return ns['compact']


compact = _compact_fn()


def _delta(user):
    """compact_remaining.py: lossless board/material delta encoding."""
    before = copy.deepcopy(user['chess_evidence'])
    e = user['chess_evidence']
    original = e['original']
    pieces = dict(x.split(':') for x in original['pieces'].split())
    material = original['material']

    def pack(v):
        if isinstance(v, list):
            return [pack(x) for x in v]
        if not isinstance(v, dict):
            return v
        out = {k: pack(x) for k, x in v.items()}
        if isinstance(v.get('pieces'), str):
            current = dict(x.split(':') for x in v['pieces'].split())
            out['pieces'] = {'original_pieces_except': {s: current.get(s) for s in sorted(set(pieces) | set(current))
                                                        if pieces.get(s) != current.get(s)}}
        for key in ['material', 'material_at_pv_end']:
            if key in v:
                changes = {color: {piece: n for piece, n in counts.items() if material[color][piece] != n}
                           for color, counts in v[key].items()}
                out[key] = {'original_material_except': {cc: counts for cc, counts in changes.items() if counts}}
        return out
    for key, value in list(e.items()):
        if key != 'original':
            e[key] = pack(value)

    def unpack(v):
        if isinstance(v, list):
            return [unpack(x) for x in v]
        if not isinstance(v, dict):
            return v
        out = {k: unpack(x) for k, x in v.items()}
        if isinstance(v.get('pieces'), dict) and 'original_pieces_except' in v['pieces']:
            current = dict(pieces)
            for s, piece in v['pieces']['original_pieces_except'].items():
                if piece is None:
                    current.pop(s, None)
                else:
                    current[s] = piece
            out['pieces'] = ' '.join(s + ':' + current[s] for s in sorted(current, key=lambda s: (s[1], s[0])))
        for key in ['material', 'material_at_pv_end']:
            if key in v and 'original_material_except' in v[key]:
                counts = copy.deepcopy(material)
                for color, changes in v[key]['original_material_except'].items():
                    counts[color].update(changes)
                out[key] = counts
        return out
    assert unpack(e) == before, 'Lossless round-trip failed'
    user['delta_encoding_note'] = DELTA_NOTE
    return user


def _lists(user):
    """compact_move_lists.py: space-separated SAN/square lists."""
    before = copy.deepcopy(user['chess_evidence'])
    paths = []

    def walk(v, path=()):
        if isinstance(v, list):
            return [walk(x, path + (i,)) for i, x in enumerate(v)]
        if not isinstance(v, dict):
            return v
        out = {k: walk(x, path + (k,)) for k, x in v.items()}
        for key in ['legal_moves_san', 'pv_san', 'requested']:
            x = v.get(key)
            if isinstance(x, list) and all(isinstance(s, str) and ' ' not in s for s in x):
                out[key] = ' '.join(x)
                paths.append(path + (key,))
        for key in ['attacks_on_occupied_squares', 'white_queen_attackers']:
            if key in v:
                for sq, targets in v[key].items():
                    if isinstance(targets, list):
                        out[key][sq] = ' '.join(targets)
                        paths.append(path + (key, sq))
        return out
    user['chess_evidence'] = walk(before)
    restored = copy.deepcopy(user['chess_evidence'])
    for path in paths:
        parent = restored
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = parent[path[-1]].split()
    assert restored == before
    user['list_encoding_note'] = LIST_NOTE
    return user


def build_user(evidence, case, commentary):
    """User message exactly as the final run of run_reviews.py sent it (prepare() + the lossless
    migrations). The case-specific explicit_line_checks (hand-picked for claims in the OLD
    explanations) are removed before encoding."""
    ev = json.loads(json.dumps(case))
    for k in ('considered_evidence', 'selected_evidence'):
        ev.get(k, {}).pop('before', None)
    ev.pop('explicit_line_checks', None)
    ev = compact(ev)
    user = {'engine_settings': compact(evidence['engine']),
            'evidence_interpretation': evidence.get('interpretation', {}),
            'chess_evidence': ev, 'commentary_to_audit': commentary}
    user = json.loads(json.dumps(user, separators=(',', ':')))
    user = _delta(user)
    user = _lists(user)
    return json.dumps(user, separators=(',', ':'))
