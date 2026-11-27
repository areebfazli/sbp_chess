"""Full GPT-OSS-120B judging of 800 explanations (Llama, Gemma, DeepSeek, ChessGPT; 20 cases x 10 reps each).

  python full_judge.py build                       # 800 blinded packets + sealed mapping (no network)
  python full_judge.py pilot [--run]               # the 5 pilot packets (packets/pilot_ids.json)
  python full_judge.py run [--run] [--workers 5]   # all remaining packets (resumable)

Without --run, `pilot` and `run` are dry runs (no network). The manifest.json of this folder was
written by a `freeze` step before any review call; it is kept as the record of the run.

Every packet's user message is old_protocol.build_user() of the corrected evidence and the explanation
text. The 400 Llama and ChessGPT packets are byte-identical to the packets of the earlier
openai/gpt-6-luna study (repeated-10x, P001-P400; asserted when the packets were built, before
that study's packets were dropped from the repository); `source_packet` records the earlier id,
which follows from that study's fixed shuffle seed. Outputs are write-once: an identical rebuild
is a no-op, a different one is refused. The per-packet review loop, strict validation and quote
check are run_reviews.review_one. The runner never reads the sealed mapping.
"""
import argparse
import json
import random
import re
import sys

sys.dont_write_bytecode = True

import common as c
import old_protocol as o
import run_reviews as rr

SHUFFLE_SEED = 2026092608
PILOT_SEED = 2026092609
LUNA_SHUFFLE_SEED = 2026092601        # P001-P400 of the earlier study (its build_packets.py)
SYSTEMS = ['llama', 'gemma_4_31b', 'deepseek_v4_flash', 'chessgpt']
NARRATOR_KEYS = ['gemma_4_31b', 'deepseek_v4_flash']
PACKETS_FILE = c.PACKETS / 'packets.jsonl'
MAPPING_FILE = c.PACKETS / 'mapping_sealed.json'
BUILD_REPORT = c.PACKETS / 'build_report.json'
PILOT_IDS = c.PACKETS / 'pilot_ids.json'
DEGENERATE_RE = r'([^\w\s])\1{4,}'
LEAK_TOKENS = ['<|endoftext', 'endoftext', 'chessgpt', 'llama', '"system"', '"ours"', 'waterhorse', 'novita',
               'deepseek', 'nemotron', 'nvidia', 'gemma', 'google', 'deepinfra', 'model_key', 'akashml', 'groq']


def assert_body():
    m = c.read_json(c.LLAMA / 'manifest.json')
    system = o.system_prompt()
    assert c.sha_text(system) == m['judge']['system_prompt_sha256'] and system == m['judge']['system_prompt']
    body = c.judge_body('<SYSTEM>', '<packet user message>')
    tag = c.JUDGE['endpoint_tag']
    assert body['provider'] == {'order': [tag], 'only': [tag], 'allow_fallbacks': False, 'require_parameters': False}
    assert body['model'] == 'openai/gpt-oss-120b' and body['temperature'] == 0 and body['max_tokens'] == 16384
    assert body['reasoning'] == {'effort': 'medium'} and body['usage'] == {'include': True}
    return system


def luna_ids():
    """(system, case, rep) -> anonymous id in the earlier study: its 400 packets were listed in
    case x rep x (ours, chessgpt) order and shuffled with LUNA_SHUFFLE_SEED."""
    keys = [(s, cid, rep) for cid in c.CASE_IDS for rep in c.REPS for s in ('llama', 'chessgpt')]
    random.Random(LUNA_SHUFFLE_SEED).shuffle(keys)
    return {k: f'P{j + 1:03}' for j, k in enumerate(keys)}


# ---- build -------------------------------------------------------------------------------
def cmd_build():
    system = assert_body()
    v2 = c.read_json(c.CV / 'evidence/corrected/manifest.json')
    assert c.sha(c.EVIDENCE_V2) == v2['source_hashes']['evidence.json']
    evidence = c.read_json(c.EVIDENCE_V2)
    cases = {x['test_id']: x for x in evidence['cases']}
    assert sorted(cases) == c.CASE_IDS and not evidence.get('errors')
    want = {(cid, rep) for cid in c.CASE_IDS for rep in c.REPS}

    llama = {(r['case_id'], r['rep']): r for r in c.read_jsonl(c.LLAMA / 'generations/ours.jsonl')}
    cg = {(r['case_id'], r['rep']): r for r in c.read_jsonl(c.LLAMA / 'generations/chessgpt.jsonl')}
    nar = {k: {(r['case_id'], r['rep']): r for r in c.read_jsonl(c.GEN / f'{k}.jsonl')} for k in NARRATOR_KEYS}
    for d in [llama, cg] + list(nar.values()):
        assert set(d) == want and len(d) == 200
    texts = {'llama': {k: v['text'] for k, v in llama.items()}, 'chessgpt': {k: v['clean_text'] for k, v in cg.items()},
             **{k: {kk: v['text'] for kk, v in d.items()} for k, d in nar.items()}}

    entries = {}
    # Llama / ChessGPT packets (the same user strings as the earlier study's P-packets)
    for key, pid in luna_ids().items():
        s, cid, rep = key
        entries[key] = {'user': o.build_user(evidence, cases[cid], texts[s][(cid, rep)]),
                        'source_packet': 'repeated-10x:' + pid}
    # new Gemma / DeepSeek packets
    for k in NARRATOR_KEYS:
        for (cid, rep), r in nar[k].items():
            assert r['provider_matches_pin'] is True and r['finish_reason'] == 'stop' and r['text'].strip()
            entries[(k, cid, rep)] = {'user': o.build_user(evidence, cases[cid], r['text']), 'source_packet': None}
    assert len(entries) == 800
    for key, e in entries.items():
        decoded = json.loads(e['user'])
        assert decoded['commentary_to_audit'] == texts[key[0]][key[1:]]
        assert 'explicit_line_checks' not in decoded['chess_evidence']

    rows = []
    for (s, cid, rep), e in sorted(entries.items()):
        text = texts[s][(cid, rep)]
        rows.append({'system': s, 'case_id': cid, 'rep': rep, 'user': e['user'], 'source_packet': e['source_packet'],
                     'commentary_sha256': c.sha_text(text), 'word_count': len(text.split()),
                     'has_eot_marker': cg[(cid, rep)]['has_eot_marker'] if s == 'chessgpt' else None,
                     'degenerate_run': bool(re.search(DEGENERATE_RE, text)) if s != 'chessgpt' else None})
    random.Random(SHUFFLE_SEED).shuffle(rows)
    for j, e in enumerate(rows):
        e['anonymous_id'] = f'F{j + 1:03}'
    leaks = [{'anonymous_id': e['anonymous_id'], 'token': t} for e in rows for t in LEAK_TOKENS if t in e['user'].lower()]
    assert not leaks, leaks[:5]
    # pilot: one packet per system + one more, fixed seed
    rng = random.Random(PILOT_SEED)
    pilot = [rng.choice([e for e in rows if e['system'] == s])['anonymous_id'] for s in SYSTEMS]
    pilot.append(rng.choice([e for e in rows if e['anonymous_id'] not in pilot])['anonymous_id'])
    lines = [json.dumps({'anonymous_id': e['anonymous_id'], 'user': e['user']}, ensure_ascii=False) for e in rows]
    mapping = {'shuffle_seed': SHUFFLE_SEED, 'note': 'SEALED: never read by the review runner; joined only by analyze.py.',
               'packets': [{k: e[k] for k in ('anonymous_id', 'system', 'case_id', 'rep', 'source_packet',
                                              'commentary_sha256', 'word_count', 'has_eot_marker', 'degenerate_run')}
                           for e in rows]}
    sizes = [len(e['user']) for e in rows]
    report = {'packets': len(rows), 'per_system': {s: sum(e['system'] == s for e in rows) for s in SYSTEMS},
              'shuffle_seed': SHUFFLE_SEED, 'pilot_seed': PILOT_SEED, 'pilot_ids': pilot,
              'evidence_sha256': c.sha(c.EVIDENCE_V2), 'system_prompt_sha256': c.sha_text(system),
              'user_chars': {'min': min(sizes), 'max': max(sizes), 'mean': sum(sizes) / len(sizes)},
              'leak_check_tokens': LEAK_TOKENS, 'leaks': leaks,
              'degenerate_runs': sum(bool(e['degenerate_run']) for e in rows),
              'chessgpt_without_eot': sum(e['has_eot_marker'] is False for e in rows)}
    c.write_once(PACKETS_FILE, '\n'.join(lines) + '\n')
    c.write_once(MAPPING_FILE, json.dumps(mapping, indent=2) + '\n')
    if BUILD_REPORT.exists():
        # The frozen report also records checks against inputs that are not shipped (encoding parity
        # with the first audit, byte identity with earlier judge subsets); every recomputable value must match.
        frozen = c.read_json(BUILD_REPORT)
        differ = [k for k, v in json.loads(json.dumps(report)).items() if frozen.get(k) != v]
        if differ:
            raise c.StopStage(f'{c.rel(BUILD_REPORT)} differs in {differ}; refusing to overwrite')
    else:
        c.write_once(BUILD_REPORT, json.dumps(report, indent=2) + '\n')
    c.write_once(PILOT_IDS, json.dumps({'seed': PILOT_SEED, 'ids': pilot}, indent=2) + '\n')
    print(f'800 packets; per system {report["per_system"]}; pilot {pilot}; degenerate {report["degenerate_runs"]}; '
          f'no-EOT {report["chessgpt_without_eot"]}')


def verify_frozen_data():
    """The data pins of manifest.json: packet files, system prompt, active host and judge config.
    (The script sha256s recorded there are history and are not checked.)"""
    m = c.read_json(c.MANIFEST)
    for p in (PACKETS_FILE, MAPPING_FILE, BUILD_REPORT, PILOT_IDS):
        assert c.sha(p) == m['packets_sha256'][c.rel(p)], f'{p.name} changed since freeze'
    assert c.sha_text(o.system_prompt()) == m['judge']['system_prompt_sha256'], 'judge system prompt changed'
    assert m['active_host'] == c.ACTIVE_HOST, 'judge_host.json differs from manifest active_host'
    assert m['judge']['config'] == json.loads(json.dumps(c.JUDGE)), 'judge config differs from manifest'
    assert m['judge']['request_template'] == c.judge_body('<SYSTEM>', '<packet user message>'), \
        'request template differs from manifest'
    return m


# ---- run -------------------------------------------------------------------------------------
def cmd_run(a, pilot):
    system = assert_body()
    verify_frozen_data()
    packets = {r['anonymous_id']: r for r in c.read_jsonl(PACKETS_FILE)}
    assert len(packets) == 800
    pilot_ids = c.read_json(PILOT_IDS)['ids']
    ids = pilot_ids if pilot else sorted(packets)
    judge_dir = c.REVIEWS / c.JUDGE['key']
    if not pilot:
        done_pilot = [x for x in pilot_ids if (judge_dir / f'{x}.json').exists()]
        if len(done_pilot) < len(pilot_ids):
            sys.exit('run the pilot on this host first')
    todo = [x for x in ids if not (judge_dir / f'{x}.json').exists()]
    if not a.run:
        body = c.judge_body(system, packets[ids[0]]['user'])
        body['messages'] = [{'role': x['role'], 'content': x['content'][:100] + ' ...'} for x in body['messages']]
        print(json.dumps(body, indent=2))
        print(f'# DRY RUN ({"pilot" if pilot else "full"}): {len(todo)} of {len(ids)} not yet reviewed; host {c.ACTIVE_HOST}')
        return
    import concurrent.futures
    import threading
    import requests
    workers = max(1, min(6, a.workers))
    lock = c.acquire_run_lock()
    key, info = c.load_key()
    log = c.make_logger(key)
    live, ep = c.pinned_endpoint(c.JUDGE)
    judge_dir.mkdir(parents=True, exist_ok=True)
    rr.JUDGE_DIR, rr.ERRORS, rr.INVALID = judge_dir, judge_dir / 'http_errors.jsonl', judge_dir / 'invalid_attempts.jsonl'
    ledger = c.Ledger()
    log(f'{"pilot" if pilot else "review"} start on host {c.ACTIVE_HOST} ({ep["tag"]} {ep["provider_name"]} '
        f'{ep.get("quantization")}): {len(todo)} packet(s), workers={workers}; key '
        f'limit_remaining={info["limit_remaining"]}; ledger spent=${ledger.spent:.6f} cap=${ledger.cap:.2f}')
    abort = threading.Event()
    counts = {}
    cl = threading.Lock()

    def worker(ident):
        if abort.is_set():
            return
        try:
            status = rr.review_one(requests.Session(), packets[ident], system, key, ledger, log, c.JUDGE['max_tokens'])
        except (c.StopStage, c.BudgetStop) as exc:
            abort.set()
            log(('STOP ALL: ' if isinstance(exc, c.BudgetStop) else 'STOP STAGE: ') + str(exc))
            status = 'stopped'
        with cl:
            counts[status.split(':')[0]] = counts.get(status.split(':')[0], 0) + 1
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(worker, todo))
    finally:
        n_done = len(list(judge_dir.glob('F*.json')))
        log(f'{"pilot" if pilot else "review"} end on host {c.ACTIVE_HOST}: {counts}; {n_done}/800 on disk; '
            f'ledger spent ${ledger.spent:.6f}')
        lock.close()
    if abort.is_set():
        sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['build', 'pilot', 'run'])
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--workers', type=int, default=5)
    a = ap.parse_args()
    if a.step == 'build':
        cmd_build()
    else:
        cmd_run(a, pilot=a.step == 'pilot')


if __name__ == '__main__':
    main()
