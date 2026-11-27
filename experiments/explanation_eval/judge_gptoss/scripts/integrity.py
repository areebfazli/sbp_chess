"""Read-only integrity check of the 800 shipped GPT-OSS reviews -> reports/integrity.json. No network.

Checks: the packet files, system prompt, judge host and judge config equal the data pins in
manifest.json; 800 packets, 200 per system; every packet reviewed exactly once on the active host
and valid; each review's request is exactly judge_body(SYSTEM, packet user) for the frozen host;
every attempt served by the pinned provider and model, with finish_reason stop on the accepted
attempt; billed cost = listed price; the review runner never reads the sealed mapping; ledger total
under the cap; summary.json recomputed independently from the raw reviews.

The script sha256s recorded in manifest.json are history and are not checked (the scripts were
edited after the run, for paths and to remove dead code). A missing input file fails the checks
that need it; it does not stop the other checks.
"""
import ast
import csv
import inspect
import json
import statistics
import sys
import textwrap

sys.dont_write_bytecode = True

import common as c
import full_judge as fj
import old_protocol as o


def code_tokens(src):
    """Identifiers, attribute names and non-docstring string constants of a piece of source."""
    tree = ast.parse(textwrap.dedent(src))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(getattr(n.body[0], 'value', None), ast.Constant)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            out.append(n.value)
        elif isinstance(n, ast.Name):
            out.append(n.id)
        elif isinstance(n, ast.Attribute):
            out.append(n.attr)
    return out


def main():
    res, problems = {}, []

    def check(name, fn):
        """Run one check; fn() returns (ok, detail). A missing file or field fails only this check."""
        try:
            ok, detail = fn()
        except (OSError, KeyError, ValueError, AssertionError) as exc:
            ok, detail = False, f'{type(exc).__name__}: {exc}'
        res[name] = {'ok': bool(ok), **({'detail': detail} if detail is not None else {})}
        if not ok:
            problems.append(name)

    def load(fn, default):
        try:
            return fn()
        except (OSError, KeyError, ValueError):
            return default

    m = load(lambda: c.read_json(c.MANIFEST), {})
    packets = load(lambda: {r['anonymous_id']: r['user'] for r in c.read_jsonl(fj.PACKETS_FILE)}, {})
    mapping = load(lambda: {x['anonymous_id']: x for x in c.read_json(fj.MAPPING_FILE)['packets']}, {})
    folder = c.REVIEWS / c.JUDGE['key']
    files = sorted(folder.glob('F???.json'))
    reviews = {p.stem: c.read_json(p) for p in files}

    def frozen_data():
        try:
            fj.verify_frozen_data()
        except AssertionError as exc:
            return False, str(exc)
        return True, None
    check('frozen_data_pins_packets_prompt_host_config', frozen_data)
    check('800_packets_unique_ids', lambda: (len(packets) == 800 == len(mapping) and set(packets) == set(mapping),
                                             {'packets': len(packets), 'mapping': len(mapping)}))

    def per_system():
        per = {}
        for x in mapping.values():
            per[x['system']] = per.get(x['system'], 0) + 1
        return per == {s: 200 for s in fj.SYSTEMS}, per
    check('200_per_system', per_system)
    check('every_system_case_rep_once',
          lambda: (len({(x['system'], x['case_id'], x['rep']) for x in mapping.values()}) == 800 == len(mapping), None))
    check('every_packet_reviewed_exactly_once',
          lambda: (bool(packets) and sorted(reviews) == sorted(packets), {'reviews': len(reviews)}))

    bad = {'status': [], 'request': [], 'served': [], 'finish': [], 'price': []}
    statuses = {}
    cost_reviews = 0.0

    def scan():
        nonlocal cost_reviews
        system = o.system_prompt()
        tag = c.JUDGE['endpoint_tag']
        listed = m['judge']['endpoint_at_freeze']['pricing']
        cache_price = float(listed.get('input_cache_read') or listed['prompt'])
        for ident, r in reviews.items():
            statuses[r['status']] = statuses.get(r['status'], 0) + 1
            if r['status'] != 'valid':
                bad['status'].append(ident)
            if ident not in packets or r['request'] != c.judge_body(system, packets[ident]) \
                    or r['request']['provider']['only'] != [tag]:
                bad['request'].append(ident)
            cost_reviews += r['cost_usd_total']
            for a in r['attempts']:
                if a.get('provider_returned') != c.JUDGE['provider_name'] or \
                        not str(a.get('model_returned', '')).startswith(c.JUDGE['model']) or \
                        a.get('provider_matches_pin') is not True:
                    bad['served'].append(ident)
                if a is r['attempts'][-1] and a.get('finish_reason') != 'stop':
                    bad['finish'].append(ident)
                u = a.get('usage') or {}
                cached = (u.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
                exp = (u['prompt_tokens'] - cached) * float(listed['prompt']) + cached * cache_price \
                    + u['completion_tokens'] * float(listed['completion'])
                if abs(a['cost_usd'] - exp) > 2e-8 + 0.02 * exp:
                    bad['price'].append(ident)
        return bool(reviews), None
    check('reviews_readable_against_manifest_and_packets', scan)
    check('all_reviews_valid', lambda: (bool(reviews) and not bad['status'],
                                        {'statuses': statuses, 'not_valid': bad['status']}))
    check('request_equals_judge_body_for_frozen_host', lambda: (bool(reviews) and not bad['request'], bad['request'][:10]))
    check('served_by_pinned_provider_and_model_every_attempt',
          lambda: (bool(reviews) and not bad['served'], bad['served'][:10]))
    check('finish_reason_stop_on_accepted_attempt', lambda: (bool(reviews) and not bad['finish'], bad['finish'][:10]))
    check('billed_cost_equals_listed_price', lambda: (bool(reviews) and not bad['price'], bad['price'][:10]))

    def ledger():
        if not c.LEDGER.exists():
            return False, 'ledger.jsonl missing'
        rows = c.read_jsonl(c.LEDGER)
        lt = sum(float(e['cost_usd']) for e in rows)
        return lt <= c.SESSION_BUDGET_USD, {'ledger_total': lt, 'reviews_total': cost_reviews, 'ledger_entries': len(rows)}
    check('ledger_total_under_cap', ledger)

    # runner never reads the sealed mapping: no identifier or non-docstring string in the review code path
    def blind():
        toks = code_tokens(inspect.getsource(fj.cmd_run)) + code_tokens((c.SCRIPTS / 'run_reviews.py').read_text())
        return (not [t for t in toks if 'MAPPING' in t.upper()],
                'cmd_run and run_reviews.py reference no mapping; verify_frozen_data() only sha256-hashes the '
                'mapping file (bytes, never parsed) to detect changes')
    check('runner_never_reads_sealed_mapping', blind)

    # independent recomputation of the headline position means from raw reviews
    def recompute():
        s = c.read_json(c.REPORTS / 'summary.json')
        fen = {r['Test ID']: r['Starting FEN'] for r in csv.DictReader(c.EVAL_CASES.open(encoding='utf-8-sig'))}
        scores = {}
        for ident, r in reviews.items():
            x = mapping[ident]
            if x['case_id'] == '032':
                continue
            scores.setdefault((x['system'], x['case_id']), []).append(r['review'])
        diffs_ok = True
        detail = {}
        for comp, members in (('pooled', fj.SYSTEMS[:3]), ('llama', ['llama']), ('gemma_4_31b', ['gemma_4_31b']),
                              ('deepseek_v4_flash', ['deepseek_v4_flash'])):
            for metric in ('faithfulness', 'pedagogical_value'):
                pos = {}
                for cid in c.CASE_IDS:
                    if cid == '032':
                        continue
                    ours = statistics.fmean(statistics.fmean(v[metric] for v in scores[(mm, cid)]) for mm in members)
                    cg = statistics.fmean(v[metric] for v in scores[('chessgpt', cid)])
                    pos.setdefault(fen[cid], []).append((ours, cg))
                o_mean = statistics.fmean(statistics.fmean(a for a, _ in v) for v in pos.values())
                c_mean = statistics.fmean(statistics.fmean(b for _, b in v) for v in pos.values())
                got = s['comparisons'][comp]['primary_17_positions']['metrics'][metric]
                ok = len(pos) == 17 and abs(got['ours_mean'] - o_mean) < 1e-9 and abs(got['chessgpt_mean'] - c_mean) < 1e-9
                diffs_ok &= ok
                detail[f'{comp}/{metric}'] = {'recomputed': [o_mean, c_mean], 'summary': [got['ours_mean'], got['chessgpt_mean']]}
        return diffs_ok, detail
    check('summary_recomputed_from_raw_reviews', recompute)

    def not_partial():
        s = c.read_json(c.REPORTS / 'summary.json')
        return s['partial'] is False and s['n_valid'] == 800, None
    check('summary_not_partial', not_partial)

    res['host'] = {'active': c.ACTIVE_HOST, 'amendments': m.get('amendments')}
    out = {'generated_utc': c.stamp(), 'ok': not problems, 'problems': problems, 'checks': res}
    c.REPORTS.mkdir(exist_ok=True)
    (c.REPORTS / 'integrity.json').write_text(json.dumps(out, indent=2) + '\n')
    print('INTEGRITY', 'OK' if not problems else f'PROBLEMS: {problems}')
    for k, v in res.items():
        if isinstance(v, dict) and 'ok' in v:
            print(f"  {'ok ' if v['ok'] else 'BAD'} {k}")


if __name__ == '__main__':
    main()
