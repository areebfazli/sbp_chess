"""Generate "ours" explanations with one of the two new narrator models (Gemma 4 31B, DeepSeek V4 Flash):
20 cases x 10 reps -> generations/<model_key>.jsonl (resumable). GENERATION ONLY.

Copied from ../repeated-10x/scripts/generate_ours.py (the completed Llama run) and
parametrized per narrator model. The prompts are built exactly as in the Llama run:
the definitions PN, GEN_MODEL, GEN_SYSTEM, compute_facts and generate_explanation
are extracted with `ast` from narrator/regenerate_final_explanations.py and
executed in an isolated namespace with a capturing `chat` stub (the module
itself is never imported or run). The extracted segments and their sha256 are
checked against the frozen extracts (this folder's and the Llama run's). The
20 (system, user) pairs are then ASSERTED to
be byte-identical to the pairs recorded for the Llama run, both in
repeated-10x/generations/narrator_prompts.json and in every record of
repeated-10x/generations/ours.jsonl. Their sha256s go to generations/prompt_hashes.json.

Differences from the Llama script (all logged in README.md):
  * --model selects the narrator config (common.NARRATORS); thinking is OFF for all.
  * --workers N (<= 4) requests in flight per model.
  * the saved `text` has leaked <think>...</think> blocks removed (only when
    present); `raw_content` is untouched and `think_blocks_stripped` counts them.
  * extra fields: model_key, reasoning_setting, reasoning_param_sent,
    reasoning_tokens, reasoning_text_returned, cost_matches_pinned_price.

  python generate_narrators.py --check                                   # no network
  python generate_narrators.py --model gemma_4_31b --run --workers 3     # all missing of the 200
"""
import argparse
import ast
import builtins
import concurrent.futures as cf
import csv
import json
import re
import sys
import threading
import time

import chess

import common as c

RUN_ID_FMT = 'narrators10x-{key}-v1'
EXTRACT = c.GEN / 'narrator_prompt_extract.json'
PROMPTS = c.GEN / 'narrator_prompts.json'
PROMPT_HASHES = c.GEN / 'prompt_hashes.json'
WANTED = ['PN', 'GEN_MODEL', 'GEN_SYSTEM', 'compute_facts', 'generate_explanation']
REQUEST_KEYS = ['model', 'endpoint_tag', 'provider_name', 'quantization', 'temperature', 'max_tokens', 'reasoning',
                'price_in_per_m', 'price_out_per_m']
INPUT_KEYS = ['run_id', 'prompt_source_sha256', 'appendix_sha256', 'eval_cases_sha256', 'prompt_hashes_sha256']
_SENTINEL = object()


# ---- prompts (verbatim copy of the Llama extraction) ------------------------------
def extract_segments():
    src = c.REGEN_SRC.read_text()
    tree = ast.parse(src)
    segs = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            name = node.name
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        else:
            continue
        if name in WANTED:
            assert name not in segs, f'duplicate top-level definition {name}'
            segs[name] = ast.get_source_segment(src, node)
    assert set(segs) == set(WANTED), f'missing {set(WANTED) - set(segs)}'
    return segs


def load_narrator():
    """Return (build_prompt(row) -> dict, extract_record). Checks the extracted segments and their
    sha256 against the frozen extract of this folder and of the Llama run."""
    segs = extract_segments()
    seg_sha = {k: c.sha_text(v) for k, v in segs.items()}
    record = c.read_json(EXTRACT)
    for name, frozen in (('this run', record), ('the Llama run', c.read_json(c.LLAMA_EXTRACT))):
        assert frozen['segments'] == segs, f'extracted prompt segments differ from {name}'
        assert frozen['segment_sha256'] == seg_sha, f'segment sha256 differs from {name}'
    src = c.REGEN_SRC.read_text()
    assert all(v in src for v in segs.values())
    ns = {'__builtins__': builtins, 'chess': chess}
    for name in ['PN', 'GEN_MODEL', 'GEN_SYSTEM', 'compute_facts']:
        exec(compile(segs[name], str(c.REGEN_SRC), 'exec'), ns)
    captured = []

    def chat(model, system, user, temp):
        captured.append({'model': model, 'system': system, 'user': user, 'temperature': temp})
        return _SENTINEL

    ns['chat'] = chat
    exec(compile(segs['generate_explanation'], str(c.REGEN_SRC), 'exec'), ns)

    def build(row):
        tr = ns['compute_facts'](row['Starting FEN'], row['Considered Move'])
        if not tr:
            raise ValueError(f"compute_facts returned None for {row['Test ID']} (the original main skipped such rows)")
        captured.clear()
        assert ns['generate_explanation'](row, tr) is _SENTINEL and len(captured) == 1
        cap = captured[0]
        return {'facts': tr, 'fallback_used': not tr['facts'], 'system': cap['system'], 'user': cap['user'],
                'temperature': cap['temperature'], 'original_model': cap['model']}
    return build, record


def load_rows():
    """Same row filter as the original main(), on the sha-matched inputs copy."""
    assert c.sha(c.APPENDIX) == c.APPENDIX_SHA256, 'appendix differs from the copy the runs used'
    rows = [r for r in csv.DictReader(c.APPENDIX.open())
            if (r.get('Blocked By') or '').strip() and r.get('Test ID') != 'Test ID']
    ids = [r['Test ID'] for r in rows]
    assert ids == c.CASE_IDS, f'appendix blocked-move rows {ids} != expected cases'
    evals = {r['Test ID']: r for r in csv.DictReader(c.EVAL_CASES.open(encoding='utf-8-sig'))}
    for r in rows:
        e = evals[r['Test ID']]
        for k in ('Category', 'Starting FEN', 'Considered Move', 'Blocked By', 'Selected Move'):
            assert r[k] == e[k], (r['Test ID'], k)
    return {r['Test ID']: r for r in rows}


def extract_constant(name):
    tree = ast.parse(c.REGEN_SRC.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def build_prompts():
    build, extract = load_narrator()
    rows = load_rows()
    prompts = {}
    for cid, row in rows.items():
        p = build(row)
        assert p['system'] == extract_constant('GEN_SYSTEM')
        assert p['temperature'] == c.TEMPERATURE
        prompts[cid] = p
    fallback = sorted(cid for cid, p in prompts.items() if p['fallback_used'])
    assert fallback == c.FALLBACK_CASES, f'fallback cases {fallback} != expected {c.FALLBACK_CASES}'
    assert sum(not p['fallback_used'] for p in prompts.values()) == 15
    for cid in fallback:
        assert f"playing {rows[cid]['Considered Move']} loses material for" in prompts[cid]['user']

    # --- byte-identity with the Llama run --------------------------------------------
    llama = c.read_json(c.LLAMA_PROMPTS)
    assert sorted(llama['prompts']) == sorted(prompts) == sorted(c.CASE_IDS)
    for cid, p in prompts.items():
        lp = llama['prompts'][cid]
        assert p['system'].encode() == lp['system'].encode(), f'{cid}: system prompt differs from Llama run'
        assert p['user'].encode() == lp['user'].encode(), f'{cid}: user prompt differs from Llama run'
        assert p['facts'] == lp['facts'] and p['fallback_used'] == lp['fallback_used'], cid
    llama_recs = c.read_jsonl(c.LLAMA_OURS)
    assert len(llama_recs) == 200
    for r in llama_recs:
        p = prompts[r['case_id']]
        assert r['system_prompt'].encode() == p['system'].encode(), (r['case_id'], r['rep'], 'system')
        assert r['user_prompt'].encode() == p['user'].encode(), (r['case_id'], r['rep'], 'user')
        assert r['request']['messages'] == [{'role': 'system', 'content': p['system']},
                                            {'role': 'user', 'content': p['user']}], (r['case_id'], r['rep'])

    def pair_sha(p):
        return c.sha_text(json.dumps([p['system'], p['user']], ensure_ascii=False))

    hashes = {'note': 'sha256 of each prompt (UTF-8). pair_sha256 = sha256 of json.dumps([system, user], '
                      'ensure_ascii=False). Every pair was asserted byte-identical to the Llama run '
                      '(repeated-10x/generations/narrator_prompts.json and all 200 records of ours.jsonl).',
              'llama_narrator_prompts_json_sha256': c.sha(c.LLAMA_PROMPTS),
              'llama_ours_jsonl_sha256': c.sha(c.LLAMA_OURS),
              'prompt_source_sha256': extract['source_sha256'],
              'byte_identical_to_llama_run': True,
              'cases': {cid: {'system_sha256': c.sha_text(p['system']), 'user_sha256': c.sha_text(p['user']),
                              'pair_sha256': pair_sha(p)} for cid, p in sorted(prompts.items())}}
    hashes['all_pairs_sha256'] = c.sha_text(''.join(hashes['cases'][k]['pair_sha256'] for k in sorted(prompts)))
    c.write_once(PROMPT_HASHES, json.dumps(hashes, indent=2) + '\n')

    distinct = len({(p['system'], p['user']) for p in prompts.values()})
    summary = {'source_sha256': extract['source_sha256'], 'n_cases': len(prompts),
               'geometric_fact_cases': sorted(cid for cid, p in prompts.items() if not p['fallback_used']),
               'fallback_cases': fallback, 'distinct_user_prompts': distinct,
               'byte_identical_to_llama_run': True,
               'prompts': {cid: {'system': p['system'], 'user': p['user'], 'facts': p['facts'],
                                 'fallback_used': p['fallback_used'], 'original_model_name_in_source': p['original_model']}
                           for cid, p in prompts.items()}}
    c.write_once(PROMPTS, json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    return prompts, summary, hashes


# ---- helpers -------------------------------------------------------------------------
THINK_BLOCK = re.compile(r'<think(?:ing)?>.*?</think(?:ing)?>', re.S | re.I)
THINK_OPEN_UNCLOSED = re.compile(r'<think(?:ing)?>.*\Z', re.S | re.I)
THINK_CLOSE_ONLY = re.compile(r'\A.*?</think(?:ing)?>', re.S | re.I)


def strip_think(content):
    """Remove leaked reasoning blocks. Returns (text, n_blocks_removed)."""
    n = len(THINK_BLOCK.findall(content))
    text = THINK_BLOCK.sub('', content)
    if THINK_CLOSE_ONLY.search(text):           # reasoning without an opening tag, ending in </think>
        text, k = THINK_CLOSE_ONLY.subn('', text, count=1)
        n += k
    if THINK_OPEN_UNCLOSED.search(text):        # unclosed <think>: treat the rest as reasoning
        text, k = THINK_OPEN_UNCLOSED.subn('', text, count=1)
        n += k
    return text.strip(), n


def reasoning_tokens(usage):
    d = (usage or {}).get('completion_tokens_details') or {}
    return d.get('reasoning_tokens')


def reasoning_text(message):
    parts = []
    for k in ('reasoning', 'reasoning_content'):
        v = (message or {}).get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    for d in (message or {}).get('reasoning_details') or []:
        if isinstance(d, dict):
            for k in ('text', 'summary', 'data'):
                if isinstance(d.get(k), str) and d[k].strip():
                    parts.append(d[k])
    return '\n'.join(parts)


def sentence_count(text):
    return len([s for s in re.split(r'(?<=[.!?])\s+', text.strip()) if s.strip()])


def run_config(cfg, prompt_source_sha256):
    return {'run_id': RUN_ID_FMT.format(key=cfg['key']), 'narrator': cfg,
            'body_template': c.narrator_body(cfg, '<GEN_SYSTEM>', '<user>'),
            'prompt_source_sha256': prompt_source_sha256, 'appendix_sha256': c.sha(c.APPENDIX),
            'eval_cases_sha256': c.sha(c.EVAL_CASES), 'prompt_hashes_sha256': c.sha(PROMPT_HASHES),
            'generate_narrators_sha256': c.sha(__file__), 'common_sha256': c.sha(c.SCRIPTS / 'common.py'),
            'order': 'rep-major (rep 1 all cases, then rep 2, ...), up to --workers requests in flight'}


def done_keys(path):
    recs = c.read_jsonl(path)
    keys = [(r['case_id'], r['rep']) for r in recs]
    assert len(keys) == len(set(keys)), f'duplicate (case, rep) in {path.name}'
    return set(keys), recs


# ---- main ---------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--model', choices=sorted(c.NARRATORS))
    ap.add_argument('--check', action='store_true', help='build and check the 20 prompts; no network')
    ap.add_argument('--run', action='store_true', help='make paid OpenRouter calls')
    ap.add_argument('--workers', type=int, default=1, help='requests in flight (max 4)')
    a = ap.parse_args()

    prompts, summary, hashes = build_prompts()
    print(f"prompts: {summary['n_cases']} cases, {len(summary['geometric_fact_cases'])} with geometric facts, "
          f"fallback {summary['fallback_cases']}, {summary['distinct_user_prompts']} distinct user prompts; "
          f"byte-identical to Llama run; all_pairs_sha256={hashes['all_pairs_sha256']}")
    if a.check or not a.run:
        for key, cfg in (c.NARRATORS.items() if not a.model else [(a.model, c.NARRATORS[a.model])]):
            body = c.narrator_body(cfg, prompts['006']['system'], prompts['006']['user'])
            print(f'### DRY RUN body for {key}, case 006 (no network):')
            print(json.dumps(body, indent=2, ensure_ascii=False))
        return
    if not a.model:
        sys.exit('--model is required with --run')
    assert 1 <= a.workers <= 4
    cfg = dict(c.NARRATORS[a.model])
    run_id = RUN_ID_FMT.format(key=cfg['key'])
    out_path = c.GEN / f"{cfg['key']}.jsonl"
    err_path = c.GEN / f"{cfg['key']}_errors.jsonl"
    todo_all = [(cid, r) for r in c.REPS for cid in c.CASE_IDS]
    stage = 'generate'
    cfg_path = c.GEN / f"{cfg['key']}_run_config.json"
    rc = run_config(cfg, summary['source_sha256'])
    if cfg_path.exists():
        # Anything that shapes the request or the prompts must be identical to the first generation;
        # the script sha256s in the run config are recorded, not compared.
        frozen, now = c.read_json(cfg_path), json.loads(json.dumps(rc))
        req = lambda d: ({k: d['narrator'].get(k) for k in REQUEST_KEYS},
                         d['body_template'], {k: d[k] for k in INPUT_KEYS})
        if req(frozen) != req(now):
            sys.exit('request settings or inputs changed since the first generation; refusing to mix runs')
    else:
        c.write_once(cfg_path, json.dumps(rc, indent=2) + '\n')

    import requests
    lock = c.acquire_run_lock()
    key, info = c.load_key()
    log = c.make_logger(key)
    try:
        live, ep = c.pinned_endpoint(cfg)
    except c.StopStage as exc:
        log(f'STOP MODEL {cfg["key"]} (preflight): {exc}')
        sys.exit(3)
    c.write_once(c.ENDPOINTS / f'{cfg["key"]}_{time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())}.json',
                 json.dumps(live, indent=2) + '\n')
    ledger = c.Ledger()
    log(f'{stage} start {cfg["key"]}: key limit_remaining='
        f'{info["limit_remaining"]}, ledger spent=${ledger.spent:.6f}, cap=${ledger.cap:.2f}; endpoint {ep["tag"]} '
        f'{ep["provider_name"]} {ep["quantization"]} max_completion_tokens={ep.get("max_completion_tokens")} '
        f'context={ep.get("context_length")}; reasoning={json.dumps(cfg.get("reasoning"))}; workers={a.workers}')
    cap = ep.get('max_completion_tokens') or ep.get('context_length') or 16384
    done, _ = done_keys(out_path)
    todo = [(cid, r) for cid, r in todo_all if (cid, r) not in done]
    stats = {'saved': 0, 'failed': 0}
    stop = threading.Event()
    halt = {}
    local = threading.local()

    def session():
        if not hasattr(local, 's'):
            local.s = requests.Session()
        return local.s

    def one(cid, rep):
        if stop.is_set():
            return
        p = prompts[cid]
        body = c.narrator_body(cfg, p['system'], p['user'])
        worst = c.worst_case_cost(cfg, body, cap)
        ident = f'{cid}-r{rep:02d}'
        result = None
        for content_try in range(c.MAX_ATTEMPTS):     # empty content -> new attempt (never saved as a result)
            if stop.is_set():
                return
            out, attempt = c.call(session(), cfg, body, key, ledger, stage, ident, worst, err_path, log,
                                  attempt_offset=content_try * c.MAX_ATTEMPTS)
            if out is None:
                log(f'{stage} {cfg["key"]} {ident} unavailable: {attempt}')
                break
            resp = out['response']
            choice = resp['choices'][0]
            content = (choice.get('message') or {}).get('content')
            if not isinstance(content, str) or not strip_think(content)[0]:
                c.append_jsonl(err_path, {'stage': stage, 'model_key': cfg['key'], 'id': ident,
                                          'attempt': out['attempt'], 'http_status': 200,
                                          'detail': 'empty content (after removing any reasoning block)',
                                          'raw_response': resp, 'cost_usd': out['cost_usd']}, key)
                log(f'{stage} {cfg["key"]} {ident}: empty content; retrying')
                continue
            result = out
            break
        if result is None:
            stats['failed'] += 1
            return
        resp = result['response']
        ok, served = c.verify_served(cfg, resp, session(), key)
        choice = resp['choices'][0]
        message = choice['message']
        content = message['content']
        text, n_think = strip_think(content)
        usage = resp.get('usage')
        rtok = reasoning_tokens(usage)
        rtext = reasoning_text(message)
        price_ok, price_expected = c.price_check(cfg, usage)
        rec = {'run_id': run_id, 'system': 'ours', 'model_key': cfg['key'], 'case_id': cid, 'rep': rep,
               'system_prompt': p['system'], 'user_prompt': p['user'], 'facts': p['facts'],
               'fallback_used': p['fallback_used'], 'request': body,
               'model_requested': cfg['model'], **served,
               'pinned': {k: cfg[k] for k in ('endpoint_tag', 'provider_name', 'quantization')},
               'provider_matches_pin': ok, 'temperature': cfg['temperature'],
               'max_tokens_sent': cfg.get('max_tokens'),
               'reasoning_setting': cfg['reasoning_setting'], 'reasoning_param_sent': cfg.get('reasoning'),
               'reasoning_tokens': rtok, 'reasoning_text_returned': bool(rtext),
               'reasoning_text_chars': len(rtext),
               'finish_reason': choice.get('finish_reason'),
               'native_finish_reason': choice.get('native_finish_reason'),
               'raw_content': content, 'text': text, 'think_blocks_stripped': n_think,
               'word_count': len(text.split()),
               'usage': usage, 'cost_usd': result['cost_usd'], 'cost_source': result['cost_source'],
               'cost_expected_from_pinned_price': price_expected, 'cost_matches_pinned_price': price_ok,
               'generation_id': resp.get('id'), 'raw_response': resp, 'http_status': result['status'],
               'response_headers': result['headers'], 'attempt': result['attempt'],
               'timestamp_request_utc': result['timestamp_request_utc'],
               'timestamp_response_utc': result['timestamp_response_utc'],
               'latency_seconds': result['latency_seconds']}
        c.append_jsonl(out_path, rec, key)
        stats['saved'] += 1
        log(f'{stage} {cfg["key"]} {ident} saved: provider={served["provider_returned"]} '
            f'model={served["model_returned"]} finish={choice.get("finish_reason")} words={rec["word_count"]} '
            f'sentences={sentence_count(text)} reasoning_tokens={rtok} reasoning_text={bool(rtext)} '
            f'think_stripped={n_think} tokens={(usage or {}).get("prompt_tokens")}/'
            f'{(usage or {}).get("completion_tokens")} cost=${result["cost_usd"]:.7f} price_ok={price_ok} '
            f'latency={result["latency_seconds"]:.1f}s')
        problems = []
        if ok is not True:
            problems.append(f'served by {served["provider_returned"]!r} / {served["model_returned"]!r} '
                            f'(pin not verified: {ok})')
        if price_ok is False:
            problems.append(f'billed ${result["cost_usd"]:.8f} != pinned-price ${price_expected:.8f} '
                            f'(possibly a different endpoint variant)')
        if cfg['thinking_must_be_off'] and ((rtok or 0) > 0 or rtext or n_think):
            problems.append(f'thinking not off: reasoning_tokens={rtok}, reasoning_text_chars={len(rtext)}, '
                            f'think_blocks={n_think}')
        if problems:
            raise c.StopStage(f'{stage} {cfg["key"]} {ident}: ' + '; '.join(problems) + '; record saved and flagged')

    try:
        with cf.ThreadPoolExecutor(max_workers=a.workers) as pool:
            futs = []
            for cid, rep in todo:
                futs.append(pool.submit(one, cid, rep))
            for f in cf.as_completed(futs):
                try:
                    f.result()
                except (c.StopStage, c.BudgetStop) as exc:
                    if not halt:
                        halt['exc'] = exc
                    stop.set()
        if 'exc' in halt:
            raise halt['exc']
    except c.StopStage as exc:
        log(f'STOP MODEL {cfg["key"]}: {exc}')
        sys.exit(3)
    except c.BudgetStop as exc:
        log('STOP ALL: ' + str(exc))
        sys.exit(2)
    finally:
        n_done = len(done_keys(out_path)[0])
        log(f'{stage} end {cfg["key"]}: saved {stats["saved"]} this run, failed {stats["failed"]}, '
            f'{n_done}/{len(todo_all)} on disk, ledger spent ${ledger.spent:.6f}')
        lock.close()


if __name__ == '__main__':
    main()
