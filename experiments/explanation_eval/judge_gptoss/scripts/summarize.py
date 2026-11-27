"""Aggregation and statistics for the repeated-generation study, used by analyze.py. No network.

Per metric (faithfulness, pedagogical_value):
  1. average the reps within each case x system;
  2. average duplicate-FEN cases within a position (033/037 and 001/039; verified from
     the FEN strings in eval_cases.csv); exclude case 032 -> 17 positions;
  3. paired differences (ours - ChessGPT): mean, median, ours-higher / ties / ChessGPT-higher;
     exact two-sided sign test; exact Wilcoxon signed-rank test (full enumeration of the
     sign-flip distribution with average ranks for ties, zeros dropped; no scipy in the venv);
     Holm adjustment across the 4 tests of each analysis block (2 metrics x 2 tests);
     95% percentile bootstrap CI of the mean paired difference over positions
     (10,000 resamples, fixed seed).
Consistency: within-position SD across reps per system.
Sensitivity: (a) exclude ChessGPT responses without <|endoftext|>; (b) case level, 19 cases
(no FEN merge); (c) rep 1 only;
(d) exclude our outputs with a degenerate character run (provider artefact).
Human agreement: Spearman between the human reviewer's earlier 0-1 scores and judge scores on the
200 ChessGPT responses and at position level (permutation p, 10,000, fixed seed).

analyze() and to_markdown() are the single-judge summary of the earlier study; they are kept for
the self-test, which exercises every statistic above end to end on synthetic data.

  python summarize.py --selftest       # unit checks + a synthetic end-to-end run (no real data read)
"""
import argparse
import csv
import itertools
import math
import random
import statistics

import common as c

METRICS = ['faithfulness', 'pedagogical_value']
SYSTEMS = ['ours', 'chessgpt']
BOOT_SEED = 2026092603
PERM_SEED = 2026092604
N_BOOT = 10000
N_PERM = 10000


# ---------------------------------------------------------------- statistics
def sign_test(diffs):
    pos = sum(d > 0 for d in diffs)
    neg = sum(d < 0 for d in diffs)
    n = pos + neg
    if n == 0:
        return 1.0
    k = min(pos, neg)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def average_ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    return ranks


def wilcoxon_exact(diffs):
    """Exact two-sided Wilcoxon signed-rank p (zeros dropped, average ranks for ties).
    Null distribution of W+ by exact enumeration over the 2^n sign assignments (DP on doubled ranks)."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return {'n_nonzero': 0, 'w_plus': None, 'p': 1.0}
    ranks = average_ranks([abs(x) for x in d])
    r2 = [int(round(2 * r)) for r in ranks]
    w_obs2 = sum(r for r, x in zip(r2, d) if x > 0)
    dist = {0: 1}
    for r in r2:
        new = dict(dist)
        for s, cnt in dist.items():
            new[s + r] = new.get(s + r, 0) + cnt
        dist = new
    total2 = sum(r2)
    dev_obs = abs(2 * w_obs2 - total2)          # 2 * |W+ - E| scaled by 2
    extreme = sum(cnt for s, cnt in dist.items() if abs(2 * s - total2) >= dev_obs)
    return {'n_nonzero': n, 'w_plus': w_obs2 / 2, 'p': min(1.0, extreme / 2 ** n)}


def wilcoxon_bruteforce(diffs):
    d = [x for x in diffs if x != 0]
    if not d:
        return 1.0
    ranks = average_ranks([abs(x) for x in d])
    w = sum(r for r, x in zip(ranks, d) if x > 0)
    e = sum(ranks) / 2
    hits = 0
    for signs in itertools.product([0, 1], repeat=len(d)):
        s = sum(r for r, g in zip(ranks, signs) if g)
        hits += abs(s - e) >= abs(w - e) - 1e-12
    return hits / 2 ** len(d)


def holm(pvals):
    idx = sorted(range(len(pvals)), key=lambda i: pvals[i])
    m = len(pvals)
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(idx):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def bootstrap_ci(diffs, seed=BOOT_SEED, n_boot=N_BOOT):
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    lo = means[int(math.floor(0.025 * n_boot))]
    hi = means[int(math.ceil(0.975 * n_boot)) - 1]
    return [lo, hi]


def spearman(x, y, seed=PERM_SEED, n_perm=N_PERM):
    n = len(x)
    if n < 3:
        return {'n': n, 'rho': None, 'p_perm': None}
    rx, ry = average_ranks(x), average_ranks(y)

    def pearson(a, b):
        ma, mb = sum(a) / n, sum(b) / n
        sa = math.sqrt(sum((v - ma) ** 2 for v in a))
        sb = math.sqrt(sum((v - mb) ** 2 for v in b))
        if sa == 0 or sb == 0:
            return None
        return sum((u - ma) * (v - mb) for u, v in zip(a, b)) / (sa * sb)
    rho = pearson(rx, ry)
    if rho is None:
        return {'n': n, 'rho': None, 'p_perm': None, 'note': 'constant variable'}
    rng = random.Random(seed)
    ry2 = list(ry)
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(ry2)
        r = pearson(rx, ry2)
        hits += abs(r) >= abs(rho) - 1e-12
    return {'n': n, 'rho': rho, 'p_perm': (hits + 1) / (n_perm + 1), 'n_perm': n_perm,
            'ties_x': n - len(set(x)), 'ties_y': n - len(set(y))}


def sd(values):
    return statistics.stdev(values) if len(values) > 1 else None


# ---------------------------------------------------------------- data model
def positions_from_eval_cases():
    """case -> position key (duplicate FENs merged). Verifies the expected duplicates."""
    rows = list(csv.DictReader(c.EVAL_CASES.open(encoding='utf-8-sig')))
    by_fen = {}
    for r in rows:
        by_fen.setdefault(r['Starting FEN'], []).append(r['Test ID'])
    dups = sorted(sorted(v) for v in by_fen.values() if len(v) > 1)
    assert dups == [['001', '039'], ['033', '037']], f'unexpected duplicate-FEN groups {dups}'
    pos = {}
    for fen, ids in by_fen.items():
        for i in ids:
            pos[i] = '+'.join(sorted(ids))
    return pos


def aggregate(records, metric, case_to_unit, keep=lambda r: True):
    """-> {unit: {system: mean}} averaging reps within case x system, then cases within unit."""
    cell = {}
    for r in records:
        if r['case_id'] == c.EXCLUDED_CASE or not keep(r):
            continue
        cell.setdefault((r['system'], r['case_id']), []).append(r[metric])
    unit = {}
    for (system, case), vals in cell.items():
        unit.setdefault(case_to_unit[case], {}).setdefault(system, []).append(sum(vals) / len(vals))
    return {u: {s: sum(v) / len(v) for s, v in d.items()} for u, d in unit.items()}


def paired_block(records, case_to_unit, keep=lambda r: True, label=''):
    out = {'label': label, 'metrics': {}}
    pvals, where = [], []
    for metric in METRICS:
        agg = aggregate(records, metric, case_to_unit, keep)
        units = sorted(u for u, d in agg.items() if all(s in d for s in SYSTEMS))
        diffs = [agg[u]['ours'] - agg[u]['chessgpt'] for u in units]
        if not units:
            out['metrics'][metric] = {'n_units': 0}
            continue
        w = wilcoxon_exact(diffs)
        m = {'n_units': len(units), 'units': units,
             'ours_mean': statistics.fmean(agg[u]['ours'] for u in units),
             'chessgpt_mean': statistics.fmean(agg[u]['chessgpt'] for u in units),
             'mean_paired_difference': statistics.fmean(diffs), 'median_paired_difference': statistics.median(diffs),
             'ours_higher': sum(d > 0 for d in diffs), 'ties': sum(d == 0 for d in diffs),
             'chessgpt_higher': sum(d < 0 for d in diffs),
             'sign_test_p': sign_test(diffs), 'wilcoxon_w_plus': w['w_plus'], 'wilcoxon_n_nonzero': w['n_nonzero'],
             'wilcoxon_exact_p': w['p'], 'bootstrap_95ci_mean_difference': bootstrap_ci(diffs),
             'per_unit': {u: {'ours': agg[u]['ours'], 'chessgpt': agg[u]['chessgpt'],
                              'difference': agg[u]['ours'] - agg[u]['chessgpt']} for u in units}}
        out['metrics'][metric] = m
        pvals += [m['sign_test_p'], m['wilcoxon_exact_p']]
        where += [(metric, 'sign_test_p_holm'), (metric, 'wilcoxon_exact_p_holm')]
    if pvals:
        for (metric, name), p in zip(where, holm(pvals)):
            out['metrics'][metric][name] = p
        out['holm_family'] = f'{len(pvals)} tests in this block (2 metrics x sign/Wilcoxon)'
    return out


def consistency(records, case_to_unit):
    out = {}
    for metric in METRICS:
        per = {}
        for system in SYSTEMS:
            cell = {}
            for r in records:
                if r['system'] == system and r['case_id'] != c.EXCLUDED_CASE:
                    cell.setdefault(r['case_id'], []).append(r[metric])
            unit = {}
            for case, vals in cell.items():
                s = sd(vals)
                if s is not None:
                    unit.setdefault(case_to_unit[case], []).append(s)
            unit_sd = {u: statistics.fmean(v) for u, v in unit.items()}
            per[system] = {'mean_within_position_sd': statistics.fmean(unit_sd.values()) if unit_sd else None,
                           'median_within_position_sd': statistics.median(unit_sd.values()) if unit_sd else None,
                           'positions_with_zero_sd': sum(v == 0 for v in unit_sd.values()),
                           'per_position': unit_sd}
        out[metric] = per
    return out


def human_agreement(records, human, case_to_unit):
    """human: {(case, rep): score}. Uses ChessGPT records only."""
    rows = [r for r in records if r['system'] == 'chessgpt' and (r['case_id'], r['rep']) in human]
    out = {'response_level': {}, 'position_level': {}, 'n_responses': len(rows),
           'human_mean': statistics.fmean(human.values()) if human else None}
    for metric in METRICS:
        out['response_level'][metric] = spearman([human[(r['case_id'], r['rep'])] for r in rows], [r[metric] for r in rows])
        cell_h, cell_j = {}, {}
        for r in rows:
            if r['case_id'] == c.EXCLUDED_CASE:
                continue
            cell_h.setdefault(r['case_id'], []).append(human[(r['case_id'], r['rep'])])
            cell_j.setdefault(r['case_id'], []).append(r[metric])
        uh, uj = {}, {}
        for case in cell_h:
            uh.setdefault(case_to_unit[case], []).append(statistics.fmean(cell_h[case]))
            uj.setdefault(case_to_unit[case], []).append(statistics.fmean(cell_j[case]))
        units = sorted(uh)
        out['position_level'][metric] = spearman([statistics.fmean(uh[u]) for u in units],
                                                 [statistics.fmean(uj[u]) for u in units])
    return out


def analyze(records, human, case_to_position):
    case_level = {cid: cid for cid in c.CASE_IDS}
    result = {
        'n_records': len(records),
        'counts': {s: sum(r['system'] == s for r in records) for s in SYSTEMS},
        'primary_17_positions': paired_block(records, case_to_position, label='position level, all reps'),
        'consistency': consistency(records, case_to_position),
        'sensitivity': {
            'exclude_chessgpt_without_eot': paired_block(
                records, case_to_position, keep=lambda r: not (r['system'] == 'chessgpt' and r.get('has_eot_marker') is False),
                label='position level, ChessGPT responses without <|endoftext|> removed'),
            'case_level_19': paired_block(records, case_level, label='case level, 19 cases, no FEN merge'),
            'rep1_only': paired_block(records, case_to_position, keep=lambda r: r['rep'] == 1, label='position level, rep 1 only'),
            'exclude_ours_degenerate_runs': paired_block(
                records, case_to_position, keep=lambda r: not (r['system'] == 'ours' and r.get('degenerate_run')),
                label='position level, our outputs with a degenerate character run removed'),
        },
        'human_agreement': human_agreement(records, human, case_to_position) if human else None,
    }
    return result


# ---------------------------------------------------------------- real data
def read_human():
    """The human reviewer's earlier 0-1 scores of the 200 ChessGPT responses: {(case, rep): score}."""
    import openpyxl
    ws = openpyxl.load_workbook(c.HUMAN_XLSX, read_only=True, data_only=True).worksheets[0]
    cells = {(row, col): ws[f'{col}{row}'].value for row in range(1, 22) for col in 'ABCDEFGHIJK'}
    assert cells[(1, 'A')] == 'PROMPT' and [str(cells[(1, col)]) for col in 'BCDEFGHIJK'] == [str(i) for i in c.REPS]
    human = {}
    for i, cid in enumerate(c.CASE_IDS):
        assert cells[(i + 2, 'A')] == f'prompt{i + 2}.txt'
        for rep, col in zip(c.REPS, 'BCDEFGHIJK'):
            v = float(cells[(i + 2, col)])
            assert 0 <= v <= 1
            human[(cid, rep)] = v
    assert len(human) == 200
    return human


def to_markdown(summary):
    lines = [f"# Repeated-generation study: summary{' (PARTIAL)' if summary.get('partial') else ''}", '']
    for judge, res in summary['judges'].items():
        lines += [f'## Judge {judge}', '', f"Valid review records: {res['n_records']} {res['counts']}; statuses {res['statuses']}", '']
        blocks = [('Primary (17 positions)', res['primary_17_positions'])] + \
                 [(k, v) for k, v in res['sensitivity'].items()]
        for title, b in blocks:
            lines += [f'### {title}', '', b['label'], '',
                      '| Metric | n | Ours | ChessGPT | Mean diff [95% CI] | Median | +/0/- | Sign p (Holm) | Wilcoxon p (Holm) |',
                      '|---|---|---|---|---|---|---|---|---|']
            for metric in METRICS:
                m = b['metrics'].get(metric, {})
                if not m.get('n_units'):
                    lines.append(f'| {metric} | 0 | | | | | | | |')
                    continue
                ci = m['bootstrap_95ci_mean_difference']
                lines.append(f"| {metric} | {m['n_units']} | {m['ours_mean']:.2f} | {m['chessgpt_mean']:.2f} | "
                             f"{m['mean_paired_difference']:.2f} [{ci[0]:.2f}, {ci[1]:.2f}] | {m['median_paired_difference']:.2f} | "
                             f"{m['ours_higher']}/{m['ties']}/{m['chessgpt_higher']} | {m['sign_test_p']:.4g} ({m['sign_test_p_holm']:.4g}) | "
                             f"{m['wilcoxon_exact_p']:.4g} ({m['wilcoxon_exact_p_holm']:.4g}) |")
            lines.append('')
        lines += ['### Consistency (mean within-position SD across reps)', '', '| Metric | Ours | ChessGPT |', '|---|---|---|']
        for metric in METRICS:
            cm = res['consistency'][metric]
            f = lambda v: 'n/a' if v is None else f'{v:.2f}'
            lines.append(f"| {metric} | {f(cm['ours']['mean_within_position_sd'])} | {f(cm['chessgpt']['mean_within_position_sd'])} |")
        lines.append('')
        if res.get('human_agreement'):
            h = res['human_agreement']
            lines += ['### Agreement with human scores (ChessGPT responses only)', '',
                      f"Human mean {h['human_mean']:.3f} over {h['n_responses']} responses.", '',
                      '| Metric | level | n | Spearman rho | perm p |', '|---|---|---|---|---|']
            for level in ('response_level', 'position_level'):
                for metric in METRICS:
                    s = h[level][metric]
                    rho = 'n/a' if s.get('rho') is None else f"{s['rho']:.3f}"
                    p = 'n/a' if s.get('p_perm') is None else f"{s['p_perm']:.4g}"
                    lines.append(f"| {metric} | {level} | {s['n']} | {rho} | {p} |")
            lines.append('')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- self-test
def selftest():
    # sign test
    assert abs(sign_test([1] * 9 + [-1]) - 22 / 1024) < 1e-15
    assert sign_test([0, 0]) == 1.0
    # Wilcoxon: all 10 positive, distinct -> p = 2/1024
    assert abs(wilcoxon_exact(list(range(1, 11)))['p'] - 2 / 1024) < 1e-15
    # [1..9, -10]: W+ = 45; #subsets of {1..10} with sum <= 10 is 43 -> two-sided p = 86/1024
    assert abs(wilcoxon_exact([1, 2, 3, 4, 5, 6, 7, 8, 9, -10])['p'] - 86 / 1024) < 1e-15
    rng = random.Random(1)
    for _ in range(200):     # DP equals brute force, with ties and zeros
        d = [rng.choice([-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 3]) for _ in range(rng.randint(1, 11))]
        assert abs(wilcoxon_exact(d)['p'] - wilcoxon_bruteforce(d)) < 1e-12, d
    # Holm
    adj = holm([0.01, 0.04, 0.03, 0.005])
    assert all(abs(a - b) < 1e-12 for a, b in zip(adj, [0.03, 0.06, 0.06, 0.02])), adj
    # Spearman without ties equals the classic formula
    x = [rng.random() for _ in range(15)]
    y = [v + rng.gauss(0, 0.3) for v in x]
    rx, ry = average_ranks(x), average_ranks(y)
    classic = 1 - 6 * sum((a - b) ** 2 for a, b in zip(rx, ry)) / (15 * (15 ** 2 - 1))
    assert abs(spearman(x, y, n_perm=200)['rho'] - classic) < 1e-12
    # average ranks
    assert average_ranks([3, 1, 3, 2]) == [3.5, 1.0, 3.5, 2.0]
    # bootstrap of a constant difference
    assert bootstrap_ci([1.0] * 17, n_boot=500) == [1.0, 1.0]

    # Synthetic end-to-end: known structure, no real review data read.
    case_to_position = positions_from_eval_cases()
    positions = sorted({case_to_position[x] for x in c.CASE_IDS if x != c.EXCLUDED_CASE})
    assert len(positions) == 17
    rng = random.Random(7)
    records, human = [], {}
    for cid in c.CASE_IDS:
        for rep in c.REPS:
            base = 2 if cid in ('009', '027') else 1          # two cases where ChessGPT is as good as ours
            ours_f = 4 if base == 1 else 2
            records.append({'system': 'ours', 'case_id': cid, 'rep': rep, 'faithfulness': ours_f,
                            'pedagogical_value': rng.choice([3, 4]), 'degenerate_run': rep == 10 and cid == '001'})
            cf = base if rep != 5 else base + 1
            records.append({'system': 'chessgpt', 'case_id': cid, 'rep': rep, 'faithfulness': cf,
                            'pedagogical_value': rng.choice([1, 2]), 'has_eot_marker': rep != 3})
            human[(cid, rep)] = 0.25 * (cf - 1)          # monotone in the judge score -> rho = 1
    res = analyze(records, human, case_to_position)
    f = res['primary_17_positions']['metrics']['faithfulness']
    assert f['n_units'] == 17 and f['ours_higher'] == 15 and f['ties'] == 0 and f['chessgpt_higher'] == 2
    # ours 4 on 15 positions and 2 on 009/027; ChessGPT mean 1.1 or 2.1
    assert abs(f['ours_mean'] - (15 * 4 + 2 * 2) / 17) < 1e-12
    assert abs(f['chessgpt_mean'] - (15 * 1.1 + 2 * 2.1) / 17) < 1e-12
    assert abs(f['sign_test_p'] - sign_test([1] * 15 + [-1] * 2)) < 1e-15
    assert res['sensitivity']['case_level_19']['metrics']['faithfulness']['n_units'] == 19
    r1 = res['sensitivity']['rep1_only']['metrics']['faithfulness']
    assert abs(r1['chessgpt_mean'] - (15 * 1 + 2 * 2) / 17) < 1e-12
    ex = res['sensitivity']['exclude_chessgpt_without_eot']['metrics']['faithfulness']
    assert abs(ex['chessgpt_mean'] - (15 * (1 + 1 / 9) + 2 * (2 + 1 / 9)) / 17) < 1e-12
    cons = res['consistency']['faithfulness']
    assert cons['ours']['mean_within_position_sd'] == 0 and cons['chessgpt']['mean_within_position_sd'] > 0
    assert abs(res['human_agreement']['response_level']['faithfulness']['rho'] - 1) < 1e-12
    assert res['human_agreement']['position_level']['faithfulness']['n'] == 17
    md = to_markdown({'partial': False, 'judges': {'synthetic': {**res, 'statuses': {'valid': 400}}}})
    assert '| faithfulness | 17 |' in md
    print('selftest OK: sign/Wilcoxon(exact, DP == brute force incl. ties)/Holm/Spearman/bootstrap checks and a '
          'synthetic 400-record end-to-end run passed.')
    print(md[:1500])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--selftest', action='store_true', required=True)
    ap.parse_args()
    selftest()


if __name__ == '__main__':
    main()
