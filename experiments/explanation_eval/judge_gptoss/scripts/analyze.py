"""Analysis of the full GPT-OSS-120B judging -> reports/summary.json + reports/summary.md. No network.

The statistics are the functions of summarize.py (from the earlier repeated-10x study, imported):
sign test, exact Wilcoxon (DP), Holm, percentile bootstrap (10,000, seed 2026092603), Spearman with
permutation p (10,000, seed 2026092604), the duplicate-FEN position map and the reps -> case -> position
aggregation (032 excluded -> 17 positions). paired_block() compares a system labelled 'ours' with
'chessgpt'; each narrator (and the pooled narrators) is relabelled 'ours' for its comparison.

  python analyze.py              # requires all 800 valid reviews
  python analyze.py --allow-partial
"""
import argparse
import json
import math
import random
import statistics
import sys

sys.dont_write_bytecode = True

import common as c
import summarize as S

NARRATORS = ['llama', 'gemma_4_31b', 'deepseek_v4_flash']
SYSTEMS = NARRATORS + ['chessgpt']
NAMES = {'llama': 'Llama 3.3 70B', 'gemma_4_31b': 'Gemma 4 31B', 'deepseek_v4_flash': 'DeepSeek V4 Flash',
         'chessgpt': 'ChessGPT', 'pooled': 'Pooled narrators (method)'}
COMPARISONS = {'pooled': NARRATORS, 'llama': ['llama'], 'gemma_4_31b': ['gemma_4_31b'],
               'deepseek_v4_flash': ['deepseek_v4_flash']}
FALLBACK_CASES = {'009', '027', '038', '047'}
METRICS = S.METRICS
FRIEDMAN_SEED = 2026092610


def load(allow_partial):
    mapping = {m['anonymous_id']: m for m in c.read_json(c.PACKETS / 'mapping_sealed.json')['packets']}
    folder = c.REVIEWS / c.JUDGE['key']
    recs, status = [], {}
    for path in sorted(folder.glob('F???.json')):
        rec = c.read_json(path)
        status[rec['status']] = status.get(rec['status'], 0) + 1
        if rec['status'] != 'valid':
            continue
        m = mapping[rec['anonymous_id']]
        u = rec['usage_last'] or {}
        recs.append({'anonymous_id': rec['anonymous_id'], 'system': m['system'], 'case_id': m['case_id'], 'rep': m['rep'],
                     'faithfulness': rec['review']['faithfulness'], 'pedagogical_value': rec['review']['pedagogical_value'],
                     'has_eot_marker': m['has_eot_marker'], 'degenerate_run': m['degenerate_run'],
                     'quote_claims': rec['quote_check']['claims'], 'quote_exact': rec['quote_check']['exact_matches'],
                     'quote_norm': rec['quote_check']['normalised_matches'],
                     'contradicted': sum(cl['status'] == 'contradicted' for cl in rec['review']['claims']),
                     'content_attempts': rec['content_attempts'], 'cost_usd': rec['cost_usd_total'],
                     'prompt_tokens': u.get('prompt_tokens'), 'completion_tokens': u.get('completion_tokens'),
                     'provider': rec['provider_returned'], 'model': rec['model_returned']})
    if len(recs) < 800 and not allow_partial:
        sys.exit(f'{len(recs)}/800 valid reviews ({status}); use --allow-partial for an inspection summary')
    return recs, status


def relabel(recs, members):
    return [dict(r, system='ours') if r['system'] in members else r
            for r in recs if r['system'] in members or r['system'] == 'chessgpt']


def add_pct(block):
    for m in block['metrics'].values():
        if m.get('n_units'):
            m['pct_improvement_over_chessgpt'] = 100 * m['mean_paired_difference'] / m['chessgpt_mean']
    return block


def comparisons(recs, c2p):
    c2c = {cid: cid for cid in c.CASE_IDS}
    out = {}
    for key, members in COMPARISONS.items():
        rr = relabel(recs, members)
        out[key] = {
            'primary_17_positions': add_pct(S.paired_block(rr, c2p, label='position level, all reps')),
            'sensitivity': {
                'exclude_chessgpt_without_eot': add_pct(S.paired_block(
                    rr, c2p, keep=lambda r: not (r['system'] == 'chessgpt' and r.get('has_eot_marker') is False),
                    label='position level, ChessGPT responses without <|endoftext|> removed')),
                'case_level_19': add_pct(S.paired_block(rr, c2c, label='case level, 19 cases, no FEN merge')),
                'rep1_only': add_pct(S.paired_block(rr, c2p, keep=lambda r: r['rep'] == 1,
                                                    label='position level, rep 1 only')),
                'exclude_degenerate_run': add_pct(S.paired_block(
                    rr, c2p, keep=lambda r: not (r['system'] == 'ours' and r.get('degenerate_run')),
                    label='position level, narrator outputs with a degenerate character run removed '
                          '(only Llama 001 r2)')),
            }}
    # Holm across the family of the three per-narrator primary comparisons (3 x 2 metrics x 2 tests)
    fam = [(k, m, t) for k in NARRATORS for m in METRICS for t in ('sign_test_p', 'wilcoxon_exact_p')]
    adj = S.holm([out[k]['primary_17_positions']['metrics'][m][t] for k, m, t in fam])
    for (k, m, t), p in zip(fam, adj):
        out[k]['primary_17_positions']['metrics'][m][t + '_holm_family12'] = p
    return out


def consistency(recs, c2p):
    out = {}
    for metric in METRICS:
        per = {}
        for system in SYSTEMS:
            cell = {}
            for r in recs:
                if r['system'] == system and r['case_id'] != c.EXCLUDED_CASE:
                    cell.setdefault(r['case_id'], []).append(r[metric])
            unit = {}
            for case, vals in cell.items():
                s = S.sd(vals)
                if s is not None:
                    unit.setdefault(c2p[case], []).append(s)
            usd = {u: statistics.fmean(v) for u, v in unit.items()}
            per[system] = {'mean_within_position_sd': statistics.fmean(usd.values()) if usd else None,
                           'positions_with_zero_sd': sum(v == 0 for v in usd.values())}
        out[metric] = per
    return out


def friedman(matrix, seed=FRIEDMAN_SEED, n_perm=10000):
    """matrix: list of blocks, each a list of k values. Tie-corrected Friedman chi-square;
    asymptotic p (chi-square, df=k-1; for df=2 the survival function is exp(-x/2)) and a
    within-block permutation p."""
    n, k = len(matrix), len(matrix[0])

    def stat(mat):
        ranks = [S.average_ranks(row) for row in mat]
        R = [sum(r[j] for r in ranks) for j in range(k)]
        ties = 0
        for row in mat:
            for v in set(row):
                t = row.count(v)
                ties += t ** 3 - t
        denom = 1 - ties / (n * (k ** 3 - k))
        q = (12 / (n * k * (k + 1)) * sum(x * x for x in R) - 3 * n * (k + 1))
        return (q / denom if denom > 0 else 0.0), [x / n for x in R]
    q, mean_ranks = stat(matrix)
    rng = random.Random(seed)
    hits = 0
    for _ in range(n_perm):
        perm = [rng.sample(row, k) for row in matrix]
        hits += stat(perm)[0] >= q - 1e-12
    p_asym = math.exp(-q / 2) if k == 3 else None
    return {'n_blocks': n, 'k': k, 'chi2': q, 'p_asymptotic_df2': p_asym, 'p_permutation': (hits + 1) / (n_perm + 1),
            'n_perm': n_perm, 'mean_ranks': mean_ranks}


def narrator_vs_narrator(recs, c2p):
    pairs = [('llama', 'gemma_4_31b'), ('llama', 'deepseek_v4_flash'), ('gemma_4_31b', 'deepseek_v4_flash')]
    out = {'pairs': {}, 'friedman': {}}
    fam = []
    for metric in METRICS:
        agg = S.aggregate(recs, metric, c2p)
        units = sorted(agg)
        assert len(units) == 17
        for a, b in pairs:
            d = [agg[u][a] - agg[u][b] for u in units]
            w = S.wilcoxon_exact(d)
            res = {'a_mean': statistics.fmean(agg[u][a] for u in units), 'b_mean': statistics.fmean(agg[u][b] for u in units),
                   'mean_difference': statistics.fmean(d), 'median_difference': statistics.median(d),
                   'a_higher': sum(x > 0 for x in d), 'ties': sum(x == 0 for x in d), 'b_higher': sum(x < 0 for x in d),
                   'sign_test_p': S.sign_test(d), 'wilcoxon_exact_p': w['p'], 'bootstrap_95ci_mean_difference': S.bootstrap_ci(d)}
            out['pairs'].setdefault(f'{a} - {b}', {})[metric] = res
            fam += [(f'{a} - {b}', metric, 'sign_test_p'), (f'{a} - {b}', metric, 'wilcoxon_exact_p')]
        out['friedman'][metric] = friedman([[agg[u][s] for s in NARRATORS] for u in units])
        out['friedman'][metric]['order'] = NARRATORS
    adj = S.holm([out['pairs'][p][m][t] for p, m, t in fam])
    for (p, m, t), v in zip(fam, adj):
        out['pairs'][p][m][t + '_holm12'] = v
    return out


def geometric_vs_fallback(recs, c2p):
    out = {}
    for metric in METRICS:
        pooled = relabel(recs, NARRATORS)
        agg = S.aggregate(recs, metric, c2p)
        aggp = S.aggregate(pooled, metric, c2p)
        for group, keep in (('geometric', lambda u: not (set(u.split('+')) & FALLBACK_CASES)),
                            ('fallback', lambda u: bool(set(u.split('+')) & FALLBACK_CASES))):
            units = sorted(u for u in agg if keep(u))
            g = {'n_positions': len(units), 'positions': units}
            for s in SYSTEMS:
                g[s] = statistics.fmean(agg[u][s] for u in units)
            g['pooled'] = statistics.fmean(aggp[u]['ours'] for u in units)
            for s in NARRATORS + ['pooled']:
                d = [(aggp[u]['ours'] if s == 'pooled' else agg[u][s]) - agg[u]['chessgpt'] for u in units]
                g[f'{s}_minus_chessgpt'] = statistics.fmean(d)
                g[f'{s}_higher_ties_lower'] = [sum(x > 0 for x in d), sum(x == 0 for x in d), sum(x < 0 for x in d)]
            out.setdefault(group, {})[metric] = g
    return out


def descriptives(recs):
    out = {}
    for s in SYSTEMS:
        rs = [r for r in recs if r['system'] == s]
        claims = sum(r['quote_claims'] for r in rs)
        out[s] = {'n': len(rs),
                  'mean_all_cases_incl_032': {m: statistics.fmean(r[m] for r in rs) for m in METRICS},
                  'score_distribution': {m: {str(v): sum(r[m] == v for r in rs) for v in range(1, 6)} for m in METRICS},
                  'claims': claims, 'exact_quotes': sum(r['quote_exact'] for r in rs),
                  'normalised_quotes': sum(r['quote_norm'] for r in rs),
                  'contradicted_claims': sum(r['contradicted'] for r in rs),
                  'reviews_with_contradicted_claim': sum(r['contradicted'] > 0 for r in rs),
                  'rerequested_reviews': sum(r['content_attempts'] > 1 for r in rs),
                  'mean_prompt_tokens': statistics.fmean(r['prompt_tokens'] for r in rs),
                  'mean_completion_tokens': statistics.fmean(r['completion_tokens'] for r in rs),
                  'cost_usd': sum(r['cost_usd'] for r in rs)}
    return out


# ---- markdown -----------------------------------------------------------------------------
def fmt_p(p):
    return 'n/a' if p is None else (f'{p:.2g}' if p < 0.001 else f'{p:.3f}')


def block_table(b, fam=False):
    L = ['| Metric | n | Narrator(s) | ChessGPT | Diff [95% CI] | % over ChessGPT | Median | +/0/− | Sign p (Holm) | '
         'Wilcoxon p (Holm)' + (' | Holm, 12-test family (sign / Wilcoxon)' if fam else '') + ' |',
         '|---|---|---|---|---|---|---|---|---|---|' + ('---|' if fam else '')]
    for metric in METRICS:
        m = b['metrics'][metric]
        ci = m['bootstrap_95ci_mean_difference']
        row = (f"| {metric} | {m['n_units']} | {m['ours_mean']:.2f} | {m['chessgpt_mean']:.2f} | "
               f"{m['mean_paired_difference']:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}] | {m['pct_improvement_over_chessgpt']:+.0f}% | "
               f"{m['median_paired_difference']:+.2f} | {m['ours_higher']}/{m['ties']}/{m['chessgpt_higher']} | "
               f"{fmt_p(m['sign_test_p'])} ({fmt_p(m['sign_test_p_holm'])}) | "
               f"{fmt_p(m['wilcoxon_exact_p'])} ({fmt_p(m['wilcoxon_exact_p_holm'])})")
        if fam:
            row += f" | {fmt_p(m['sign_test_p_holm_family12'])} / {fmt_p(m['wilcoxon_exact_p_holm_family12'])}"
        L.append(row + ' |')
    return L


def to_markdown(s):
    L = [f"# Full GPT-OSS-120B judging: summary{' (PARTIAL)' if s['partial'] else ''}", '',
         f"Judge `openai/gpt-oss-120b`, host **{s['host']['provider']}** (`{s['host']['endpoint_tag']}`, "
         f"{s['host']['quantization']}), temperature 0, reasoning effort medium, max_tokens 16384. "
         f"{s['n_valid']} valid reviews {s['statuses']}. Analysis unit: 17 positions (reps averaged within case × "
         f"system; duplicate FENs 001/039 and 033/037 merged; 032 excluded). There is no main narrator: the headline "
         f"result pools the three narrators.", '']
    L += ['## Headline: pooled narrators vs ChessGPT', '',
          'For each position, the mean over the three narrators (all reps) is compared with ChessGPT. The Holm '
          'adjustment is within this block (4 tests).', '']
    L += block_table(s['comparisons']['pooled']['primary_17_positions']) + ['']
    L += ['## Each narrator vs ChessGPT (17 positions)', '',
          'Holm in parentheses: within each narrator\'s block (4 tests). The last column is Holm across the 12 tests '
          'of the three narrators.', '']
    for k in NARRATORS:
        L += [f'### {NAMES[k]}', ''] + block_table(s['comparisons'][k]['primary_17_positions'], fam=True) + ['']
    L += ['## Sensitivity analyses (mean difference vs ChessGPT [95% CI], Wilcoxon p)', '',
          '| Comparison | Analysis | F diff [CI] | F Wilcoxon p | P diff [CI] | P Wilcoxon p |', '|---|---|---|---|---|---|']
    for k in ['pooled'] + NARRATORS:
        blocks = [('primary', s['comparisons'][k]['primary_17_positions'])] + list(s['comparisons'][k]['sensitivity'].items())
        for name, b in blocks:
            cells = []
            for metric in METRICS:
                m = b['metrics'][metric]
                ci = m['bootstrap_95ci_mean_difference']
                cells += [f"{m['mean_paired_difference']:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}] (n={m['n_units']})",
                          fmt_p(m['wilcoxon_exact_p'])]
            L.append(f"| {NAMES[k]} | {name} | " + ' | '.join(cells) + ' |')
    L += ['', '## Narrator vs narrator (17 positions)', '',
          '| Pair (a − b) | Metric | a | b | Diff [95% CI] | a higher/tie/b higher | Sign p (Holm 12) | Wilcoxon p (Holm 12) |',
          '|---|---|---|---|---|---|---|---|']
    for pair, d in s['narrator_vs_narrator']['pairs'].items():
        a, b = pair.split(' - ')
        for metric in METRICS:
            m = d[metric]
            ci = m['bootstrap_95ci_mean_difference']
            L.append(f"| {NAMES[a]} − {NAMES[b]} | {metric} | {m['a_mean']:.2f} | {m['b_mean']:.2f} | "
                     f"{m['mean_difference']:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}] | {m['a_higher']}/{m['ties']}/{m['b_higher']} | "
                     f"{fmt_p(m['sign_test_p'])} ({fmt_p(m['sign_test_p_holm12'])}) | "
                     f"{fmt_p(m['wilcoxon_exact_p'])} ({fmt_p(m['wilcoxon_exact_p_holm12'])}) |")
    L += ['', 'Friedman test across the three narrators (17 blocks; mean ranks in the order Llama, Gemma, DeepSeek; '
          'higher rank = higher score):', '']
    for metric in METRICS:
        f = s['narrator_vs_narrator']['friedman'][metric]
        L.append(f"- {metric}: χ² = {f['chi2']:.2f} (tie-corrected), asymptotic p = {fmt_p(f['p_asymptotic_df2'])}, "
                 f"permutation p = {fmt_p(f['p_permutation'])}; mean ranks "
                 + ', '.join(f'{NAMES[n]} {r:.2f}' for n, r in zip(f['order'], f['mean_ranks'])))
    L += ['', '## Geometric-fact vs fallback positions', '',
          'Fallback cases are 009, 027, 038 and 047 (4 positions); the other 13 positions are geometric-fact.', '',
          '| Group | Metric | n | Llama | Gemma | DeepSeek | Pooled | ChessGPT | Pooled − ChessGPT (+/0/−) | '
          'Llama / Gemma / DeepSeek − ChessGPT |', '|---|---|---|---|---|---|---|---|---|---|']
    for group in ('geometric', 'fallback'):
        for metric in METRICS:
            g = s['geometric_vs_fallback'][group][metric]
            L.append(f"| {group} | {metric} | {g['n_positions']} | {g['llama']:.2f} | {g['gemma_4_31b']:.2f} | "
                     f"{g['deepseek_v4_flash']:.2f} | {g['pooled']:.2f} | {g['chessgpt']:.2f} | "
                     f"{g['pooled_minus_chessgpt']:+.2f} ({'/'.join(map(str, g['pooled_higher_ties_lower']))}) | "
                     f"{g['llama_minus_chessgpt']:+.2f} / {g['gemma_4_31b_minus_chessgpt']:+.2f} / "
                     f"{g['deepseek_v4_flash_minus_chessgpt']:+.2f} |")
    L += ['', '## Consistency (mean within-position SD across the 10 reps)', '',
          '| Metric | ' + ' | '.join(NAMES[x] for x in SYSTEMS) + ' |', '|---|' + '---|' * len(SYSTEMS)]
    for metric in METRICS:
        L.append(f'| {metric} | ' + ' | '.join(f"{s['consistency'][metric][x]['mean_within_position_sd']:.2f}"
                                              for x in SYSTEMS) + ' |')
    h = s['human_agreement']
    L += ['', "## Agreement with the human reviewer's earlier ChessGPT scores (200 responses)", '',
          f"The human mean is {h['human_mean']:.3f} (0–1 scale, mostly 0). Spearman ρ with a permutation p "
          "(10,000). Ties limit ρ.", '',
          '| Metric | Level | n | ρ | perm p |', '|---|---|---|---|---|']
    for level in ('response_level', 'position_level'):
        for metric in METRICS:
            x = h[level][metric]
            rho = 'n/a' if x.get('rho') is None else f"{x['rho']:.3f}"
            L.append(f"| {metric} | {level} | {x['n']} | {rho} | {fmt_p(x.get('p_perm'))} |")
    L += ['', '## Descriptives, validity, quotes, cost', '',
          '| System | n | mean F / P (all 20 cases) | claims | exact quotes | contradicted claims | reviews with ≥1 '
          'contradicted | re-requested | mean tokens in / out | cost |', '|---|---|---|---|---|---|---|---|---|---|']
    for x in SYSTEMS:
        d = s['descriptives'][x]
        L.append(f"| {NAMES[x]} | {d['n']} | {d['mean_all_cases_incl_032']['faithfulness']:.2f} / "
                 f"{d['mean_all_cases_incl_032']['pedagogical_value']:.2f} | {d['claims']} | "
                 f"{d['exact_quotes']} ({d['exact_quotes'] / d['claims']:.0%}) | {d['contradicted_claims']} | "
                 f"{d['reviews_with_contradicted_claim']} | {d['rerequested_reviews']} | {d['mean_prompt_tokens']:.0f} / "
                 f"{d['mean_completion_tokens']:.0f} | ${d['cost_usd']:.4f} |")
    L += ['', f"Ledger total (pilot + full run, all attempts): ${s['ledger_total_usd']:.6f}. Served: {s['served']}.", '',
          'Caveats: a single automated judge; the 17 positions are a curated set, so these are not population estimates '
          'and not human learning outcomes. Blinding is partial (the systems write in different styles).', '']
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--allow-partial', action='store_true')
    a = ap.parse_args()
    recs, status = load(a.allow_partial)
    c2p = S.positions_from_eval_cases()
    human = S.read_human()
    ep = c.read_json(c.MANIFEST)['judge']['endpoint_at_freeze']
    served = {}
    for r in recs:
        served[f"{r['provider']} / {r['model']}"] = served.get(f"{r['provider']} / {r['model']}", 0) + 1
    summary = {
        'generated_utc': c.stamp(), 'partial': len(recs) < 800, 'n_valid': len(recs), 'statuses': status,
        'host': {'name': c.ACTIVE_HOST, 'provider': ep['provider_name'], 'endpoint_tag': ep['tag'],
                 'quantization': ep['quantization']},
        'served': served,
        'comparisons': comparisons(recs, c2p),
        'narrator_vs_narrator': narrator_vs_narrator(recs, c2p),
        'geometric_vs_fallback': geometric_vs_fallback(recs, c2p),
        'consistency': consistency(recs, c2p),
        'human_agreement': S.human_agreement(recs, human, c2p),
        'descriptives': descriptives(recs),
        'ledger_total_usd': sum(float(e['cost_usd']) for e in c.read_jsonl(c.LEDGER)),
    }
    stem = 'partial_summary' if summary['partial'] else 'summary'
    c.REPORTS.mkdir(exist_ok=True)
    (c.REPORTS / f'{stem}.json').write_text(json.dumps(summary, indent=2) + '\n')
    (c.REPORTS / f'{stem}.md').write_text(to_markdown(summary))
    print(f'wrote reports/{stem}.json and .md ({len(recs)} valid reviews)')


if __name__ == '__main__':
    main()
