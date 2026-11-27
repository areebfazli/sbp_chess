"""Generate our explanations: 20 cases x 10 reps -> generations/ours.jsonl (resumable).

Prompts are VERBATIM from narrator/regenerate_final_explanations.py.
That module is never imported or executed as a whole (at import it creates a Groq
client; its main overwrites a CSV and runs the old judge). Instead the source is
parsed with `ast` and only these top-level definitions are executed, in an isolated
namespace: PN, compute_facts, GEN_SYSTEM, GEN_MODEL, generate_explanation.
`generate_explanation` is run with a stub `chat` that only captures
(model, system, user, temperature), so the user template and the fallback text are
produced by the original code. Each extracted segment's text and sha256 were frozen in
generations/narrator_prompt_extract.json at the first run and are re-checked on every run
(the file's whole-file sha256 recorded there is historical: the file was later edited outside
these segments to relocate its paths).

Transport: OpenRouter, meta-llama/llama-3.3-70b-instruct pinned to Novita (bf16),
temperature 0.4, no max_tokens (the original Groq run sent none).

  python generate_ours.py --check                       # no network: build + sanity-check the 20 prompts
  python generate_ours.py --cases 001,009 --reps 1,2 --run    # pilot (4 calls)
  python generate_ours.py --run                         # everything missing (resumes)
"""
import argparse
import ast
import builtins
import csv
import json
import sys
import time

import chess

import common as c

RUN_ID = 'repeated10x-ours-llama33-novita-v1'
OUT = c.GEN / 'ours.jsonl'
ERRORS = c.GEN / 'ours_errors.jsonl'
EXTRACT = c.GEN / 'narrator_prompt_extract.json'
PROMPTS = c.GEN / 'narrator_prompts.json'
WANTED = ['PN', 'GEN_MODEL', 'GEN_SYSTEM', 'compute_facts', 'generate_explanation']
SCRIPT_KEYS = ('generate_ours_sha256', 'common_sha256')
_SENTINEL = object()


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
    """Return (build_prompt(row) -> dict, extract_record). Checks the segments against the frozen extract."""
    segs = extract_segments()
    record = c.read_json(EXTRACT)
    assert record['segments'] == segs, 'extracted prompt segments changed since freezing'
    assert record['segment_sha256'] == {k: c.sha_text(v) for k, v in segs.items()}, 'segment sha256 mismatch'
    # Every extracted segment must occur verbatim in the source text.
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


def build_prompts():
    build, extract = load_narrator()
    rows = load_rows()
    prompts = {}
    for cid, row in rows.items():
        p = build(row)
        assert p['system'] == extract_constant('GEN_SYSTEM')
        assert p['temperature'] == c.NARRATOR['temperature']
        prompts[cid] = p
    fallback = sorted(cid for cid, p in prompts.items() if p['fallback_used'])
    assert fallback == c.FALLBACK_CASES, f'fallback cases {fallback} != expected {c.FALLBACK_CASES}'
    assert sum(not p['fallback_used'] for p in prompts.values()) == 15
    for cid in fallback:
        row = rows[cid]
        assert f"playing {row['Considered Move']} loses material for" in prompts[cid]['user']
    distinct = len({(p['system'], p['user']) for p in prompts.values()})
    summary = {'source_sha256': extract['source_sha256'], 'n_cases': len(prompts),
               'geometric_fact_cases': sorted(cid for cid, p in prompts.items() if not p['fallback_used']),
               'fallback_cases': fallback, 'distinct_user_prompts': distinct,
               'original_prompts_saved_elsewhere': False,
               'note': 'The original run did not save its prompts (searched thesis_project and paper). '
                       'Checked instead: same row filter/order as main(), 15 geometric-fact cases and the '
                       'fallback sentence for 009/027/032/038/047, system prompt and temperature from the source.',
               'prompts': {cid: {'system': p['system'], 'user': p['user'], 'facts': p['facts'],
                                 'fallback_used': p['fallback_used'], 'original_model_name_in_source': p['original_model']}
                           for cid, p in prompts.items()}}
    c.write_once(PROMPTS, json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    return prompts, summary


def extract_constant(name):
    tree = ast.parse(c.REGEN_SRC.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def run_config(prompt_source_sha256):
    return {'run_id': RUN_ID, 'narrator': c.NARRATOR, 'body_template': c.narrator_body('<GEN_SYSTEM>', '<user>'),
            'prompt_source_sha256': prompt_source_sha256, 'appendix_sha256': c.sha(c.APPENDIX),
            'eval_cases_sha256': c.sha(c.EVAL_CASES), 'generate_ours_sha256': c.sha(__file__),
            'common_sha256': c.sha(c.SCRIPTS / 'common.py'), 'order': 'rep-major (rep 1 all cases, then rep 2, ...)'}


def done_keys():
    recs = c.read_jsonl(OUT)
    keys = [(r['case_id'], r['rep']) for r in recs]
    assert len(keys) == len(set(keys)), 'duplicate (case, rep) in ours.jsonl'
    return set(keys), recs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true', help='build and check the 20 prompts; no network')
    ap.add_argument('--run', action='store_true', help='make paid OpenRouter calls')
    ap.add_argument('--cases', help='comma-separated case ids (default: all 20)')
    ap.add_argument('--reps', help='comma-separated reps (default: 1..10)')
    a = ap.parse_args()

    prompts, summary = build_prompts()
    print(f"prompts: {summary['n_cases']} cases, {len(summary['geometric_fact_cases'])} with geometric facts, "
          f"fallback {summary['fallback_cases']}, {summary['distinct_user_prompts']} distinct user prompts")
    cases = a.cases.split(',') if a.cases else c.CASE_IDS
    reps = [int(x) for x in a.reps.split(',')] if a.reps else c.REPS
    assert set(cases) <= set(c.CASE_IDS) and set(reps) <= set(c.REPS)
    if a.check or not a.run:
        body = c.narrator_body(prompts[cases[0]]['system'], prompts[cases[0]]['user'])
        print(f'### DRY RUN example body for case {cases[0]} (no network):')
        print(json.dumps(body, indent=2, ensure_ascii=False))
        done, _ = done_keys()
        todo = [(cid, r) for r in reps for cid in cases if (cid, r) not in done]
        print(f'# {len(todo)} generation(s) would be requested. Add --run to call OpenRouter.')
        return

    cfg_path = c.GEN / 'ours_run_config.json'
    cfg = run_config(summary['source_sha256'])
    if cfg_path.exists():
        # The request settings and inputs must be unchanged; the script sha256s are recorded, not compared.
        frozen, now = c.read_json(cfg_path), json.loads(json.dumps(cfg))
        if {k: v for k, v in frozen.items() if k not in SCRIPT_KEYS} != {k: v for k, v in now.items() if k not in SCRIPT_KEYS}:
            sys.exit('generation config or inputs changed since the first generation; refusing to mix runs')
    else:
        c.write_once(cfg_path, json.dumps(cfg, indent=2) + '\n')

    import requests
    lock = c.acquire_run_lock()
    key, info = c.load_key()
    log = c.make_logger(key)
    live, ep = c.pinned_endpoint(c.NARRATOR)
    c.write_once(c.GEN / f'endpoint_preflight_{time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())}.json',
                 json.dumps(live, indent=2) + '\n')
    ledger = c.Ledger()
    log(f'generate start: key limit_remaining={info["limit_remaining"]}, '
        f'ledger spent=${ledger.spent:.6f}, cap=${ledger.cap:.2f}; endpoint {ep["tag"]} {ep["provider_name"]} '
        f'{ep["quantization"]} max_completion_tokens={ep.get("max_completion_tokens")} context={ep.get("context_length")}')
    cap = ep.get('max_completion_tokens') or ep.get('context_length') or 16384
    session = requests.Session()
    done, _ = done_keys()
    todo = [(cid, r) for r in reps for cid in cases if (cid, r) not in done]
    saved = failed = 0
    try:
        for cid, rep in todo:
            p = prompts[cid]
            body = c.narrator_body(p['system'], p['user'])
            worst = c.worst_case_cost(c.NARRATOR, body, cap)
            ident = f'{cid}-r{rep:02d}'
            result = None
            for content_try in range(c.MAX_ATTEMPTS):     # empty content -> new attempt (never saved as a result)
                out, attempt = c.call(session, c.NARRATOR, body, key, ledger, 'generate', ident, worst, ERRORS, log,
                                      attempt_offset=content_try * c.MAX_ATTEMPTS)
                if out is None:
                    log(f'generate {ident} unavailable: {attempt}')
                    break
                resp = out['response']
                choice = resp['choices'][0]
                content = (choice.get('message') or {}).get('content')
                if not isinstance(content, str) or not content.strip():
                    c.append_jsonl(ERRORS, {'stage': 'generate', 'id': ident, 'attempt': out['attempt'],
                                            'http_status': 200, 'detail': 'empty content', 'raw_response': resp,
                                            'cost_usd': out['cost_usd']}, key)
                    log(f'generate {ident}: empty content; retrying')
                    continue
                result = out
                break
            if result is None:
                failed += 1
                continue
            resp = result['response']
            ok, served = c.verify_served(c.NARRATOR, resp, session, key)
            choice = resp['choices'][0]
            content = choice['message']['content']
            rec = {'run_id': RUN_ID, 'system': 'ours', 'case_id': cid, 'rep': rep,
                   'system_prompt': p['system'], 'user_prompt': p['user'], 'facts': p['facts'],
                   'fallback_used': p['fallback_used'], 'request': body,
                   'model_requested': c.NARRATOR['model'], **served,
                   'pinned': {k: c.NARRATOR[k] for k in ('endpoint_tag', 'provider_name', 'quantization')},
                   'provider_matches_pin': ok, 'temperature': c.NARRATOR['temperature'],
                   'max_tokens_sent': None, 'finish_reason': choice.get('finish_reason'),
                   'native_finish_reason': choice.get('native_finish_reason'),
                   'raw_content': content, 'text': content.strip(), 'word_count': len(content.split()),
                   'usage': resp.get('usage'), 'cost_usd': result['cost_usd'], 'cost_source': result['cost_source'],
                   'generation_id': resp.get('id'), 'raw_response': resp, 'http_status': result['status'],
                   'response_headers': result['headers'], 'attempt': result['attempt'],
                   'timestamp_request_utc': result['timestamp_request_utc'],
                   'timestamp_response_utc': result['timestamp_response_utc'],
                   'latency_seconds': result['latency_seconds']}
            c.append_jsonl(OUT, rec, key)
            saved += 1
            log(f'generate {ident} saved: provider={served["provider_returned"]} model={served["model_returned"]} '
                f'finish={choice.get("finish_reason")} words={rec["word_count"]} cost=${result["cost_usd"]:.6f} '
                f'latency={result["latency_seconds"]:.1f}s')
            if ok is not True:
                raise c.StopStage(f'generate {ident}: served by {served["provider_returned"]!r} / '
                                  f'{served["model_returned"]!r} (pin not verified: {ok}); record saved and flagged')
    except c.StopStage as exc:
        log('STOP STAGE: ' + str(exc))
        sys.exit(3)
    except c.BudgetStop as exc:
        log('STOP ALL: ' + str(exc))
        sys.exit(2)
    finally:
        log(f'generate end: saved {saved}, failed {failed}, ledger spent ${ledger.spent:.6f}')
        lock.close()


if __name__ == '__main__':
    main()
