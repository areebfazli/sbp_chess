"""Analyse the human reviewer's returned scores (no network).

Joins Human_Evaluation_Blinded_Explanations_scored.xlsx with mapping_sealed.json, checks that the
returned rows match the sheet that was sent, and reports: human means per system on the 17 positions,
each narrator and the pooled narrators vs ChessGPT (paired by position), geometric-fact vs fallback
positions, agreement with the GPT-OSS judge on the same explanations, and test-retest agreement on the
10 repeated ChessGPT items. Writes reports/human_summary.json and .md.
"""
import itertools
import json
import math
import random
import statistics as st
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parents[1]
CV = HERE.parent
NARRATORS = ['llama_3_3_70b', 'gemma_4_31b', 'deepseek_v4_flash']
NAMES = {'llama_3_3_70b': 'Llama-3.3-70B', 'gemma_4_31b': 'Gemma-4-31B', 'deepseek_v4_flash': 'DeepSeek-V4-Flash',
         'chessgpt': 'ChessGPT', 'pooled': 'Three narrators'}
FALLBACK = {'009', '027', '038', '047'}
GPTOSS_KEY = {'llama_3_3_70b': 'llama', 'gemma_4_31b': 'gemma_4_31b', 'deepseek_v4_flash': 'deepseek_v4_flash',
              'chessgpt': 'chessgpt'}


def sign_test(d):
    n = sum(1 for x in d if x != 0)
    k = sum(1 for x in d if x > 0)
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def wilcoxon_exact(d):
    """Two-sided exact signed-rank test (zeros dropped, average ranks for ties)."""
    nz = [x for x in d if x != 0]
    n = len(nz)
    if n == 0:
        return 1.0
    order = sorted(range(n), key=lambda i: abs(nz[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(nz[order[j + 1]]) == abs(nz[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w = sum(r for r, x in zip(ranks, nz) if x > 0)
    total = sum(ranks)
    dev = abs(w - total / 2)
    count = sum(1 for signs in itertools.product((0, 1), repeat=n)
                if abs(sum(r for r, s in zip(ranks, signs) if s) - total / 2) >= dev - 1e-9)
    return count / 2 ** n


def spearman(x, y):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = rank(x), rank(y)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else float('nan')


def perm_p(x, y, n=10000, seed=2026092802):
    obs = abs(spearman(x, y))
    rng = random.Random(seed)
    y2 = list(y)
    hits = 0
    for _ in range(n):
        rng.shuffle(y2)
        if abs(spearman(x, y2)) >= obs - 1e-12:
            hits += 1
    return (hits + 1) / (n + 1)


def bootstrap_ci(d, n=10000, seed=2026092803):
    rng = random.Random(seed)
    means = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def compare(a, b):
    d = [x - y for x, y in zip(a, b)]
    lo, hi = bootstrap_ci(d)
    return {'n': len(d), 'mean_a': st.mean(a), 'mean_b': st.mean(b), 'mean_diff': st.mean(d),
            'ci95': [lo, hi], 'median_diff': st.median(d),
            'a_higher_ties_b_higher': [sum(x > 0 for x in d), sum(x == 0 for x in d), sum(x < 0 for x in d)],
            'sign_p': sign_test(d), 'wilcoxon_p': wilcoxon_exact(d)}


def main():
    mapping = json.loads((HERE / 'mapping_sealed.json').read_text())
    sent = openpyxl.load_workbook(HERE / 'Human_Evaluation_Blinded_Explanations.xlsx')['Scoring']
    back = openpyxl.load_workbook(HERE / 'Human_Evaluation_Blinded_Explanations_scored.xlsx', data_only=True)
    ws = back['Scoring']
    sent_rows = list(sent.iter_rows(min_row=2, values_only=True))
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(rows) == len(sent_rows) == 78
    for r, s in zip(rows, sent_rows):
        assert r[0] == s[0] and r[1] == s[1] and r[4:8] == s[4:8], f'row {r[0]} differs from the sheet sent'
        assert isinstance(r[8], (int, float)) and 0 <= r[8] <= 1, f'bad score {r[0]}: {r[8]!r}'
    human = {r[0]: float(r[8]) for r in rows}
    comments = {r[0]: r[9] for r in rows if r[9]}
    ins = back['Instructions']
    scale_answers = {ins.cell(row=i, column=1).value: ins.cell(row=i, column=2).value for i in (13, 14, 15)}

    # GPT-OSS judge scores for the same explanations
    gm = json.loads((CV / 'judge_gptoss/packets/mapping_sealed.json').read_text())['packets']
    judge = {}
    for p in gm:
        rec = json.loads((CV / 'judge_gptoss/reviews/gptoss120b_akashml_medium' / f'{p["anonymous_id"]}.json').read_text())
        judge[(p['system'], p['case_id'], p['rep'])] = rec['review']
    inv = {v: k for k, v in GPTOSS_KEY.items()}
    judge = {(inv.get(s, s), c, r): v for (s, c, r), v in judge.items()}

    main_items = {k: v for k, v in mapping.items() if v['role'] == 'main'}
    positions = sorted({v['position'] for v in main_items.values()})
    score = {(v['system'], v['position']): human[k] for k, v in main_items.items()}
    per_sys = {s: [score[(s, p)] for p in positions] for s in NARRATORS + ['chessgpt']}
    per_sys['pooled'] = [st.mean(score[(s, p)] for s in NARRATORS) for p in positions]

    out = {'n_items': 78, 'n_main': len(main_items), 'positions': positions, 'scale_definition': scale_answers,
           'means': {s: st.mean(v) for s, v in per_sys.items()}, 'vs_chessgpt': {}, 'narrator_pairs': {},
           'geometric_vs_fallback': {}, 'judge_agreement': {}, 'test_retest': {}}
    for s in NARRATORS + ['pooled']:
        out['vs_chessgpt'][s] = compare(per_sys[s], per_sys['chessgpt'])
    for a, b in itertools.combinations(NARRATORS, 2):
        out['narrator_pairs'][f'{a} - {b}'] = compare(per_sys[a], per_sys[b])
    for group, sel in (('geometric', [p for p in positions if not set(p.split('+')) & FALLBACK]),
                       ('fallback', [p for p in positions if set(p.split('+')) & FALLBACK])):
        idx = [positions.index(p) for p in sel]
        g = {s: [per_sys[s][i] for i in idx] for s in per_sys}
        out['geometric_vs_fallback'][group] = {'n_positions': len(idx),
                                               'means': {s: st.mean(v) for s, v in g.items()},
                                               'pooled_vs_chessgpt': compare(g['pooled'], g['chessgpt'])}

    # human vs judge on identical explanations
    for label, keys in (('main_68', list(main_items)), ('all_78', list(mapping))):
        hs = [human[k] for k in keys]
        for metric in ('faithfulness', 'pedagogical_value'):
            js = [judge[(mapping[k]['system'], mapping[k]['case_id'], mapping[k]['rep'])][metric] for k in keys]
            out['judge_agreement'][f'{label}_{metric}'] = {'n': len(keys), 'spearman': spearman(hs, js),
                                                          'perm_p': perm_p(hs, js)}
    for metric in ('faithfulness', 'pedagogical_value'):
        hs, js = [], []
        for p in positions:
            for s in NARRATORS + ['chessgpt']:
                k = next(k for k, v in main_items.items() if v['system'] == s and v['position'] == p)
                hs.append(human[k])
                js.append(judge[(s, mapping[k]['case_id'], mapping[k]['rep'])][metric])
        out['judge_agreement'][f'system_means_{metric}'] = {
            'human_means': {s: out['means'][s] for s in NARRATORS + ['chessgpt']},
            'judge_means_same_items': {s: st.mean(judge[(s, main_items[k]['case_id'], main_items[k]['rep'])][metric]
                                                  for k in main_items if main_items[k]['system'] == s)
                                       for s in NARRATORS + ['chessgpt']}}

    rep = {k: v for k, v in mapping.items() if v['role'] == 'consistency_check'}
    now = [human[k] for k in rep]
    before = [v['earlier_human_score'] for v in rep.values()]
    out['test_retest'] = {'n': len(rep), 'items': {k: {'earlier': v['earlier_human_score'], 'now': human[k],
                                                       'case_rep': f"{v['case_id']} r{v['rep']}"} for k, v in rep.items()},
                          'mean_abs_diff': st.mean(abs(a - b) for a, b in zip(now, before)),
                          'exact_agreement': sum(a == b for a, b in zip(now, before)) / len(rep),
                          'within_0_2': sum(abs(a - b) <= 0.2 for a, b in zip(now, before)) / len(rep),
                          'mean_earlier': st.mean(before), 'mean_now': st.mean(now),
                          'spearman': spearman(now, before)}
    # all 27 ChessGPT items were also in the reviewer's earlier 200-item scoring, not only the 10 planned repeats
    import sys
    sys.path.insert(0, str(HERE / 'scripts'))
    import build_sheet
    earlier = build_sheet.human_scores(build_sheet.load('chessgpt', build_sheet.SOURCES['chessgpt']))
    for label, keys in (('chessgpt_main_17', [k for k, v in mapping.items() if v['system'] == 'chessgpt' and v['role'] == 'main']),
                        ('chessgpt_all_27', [k for k, v in mapping.items() if v['system'] == 'chessgpt'])):
        e = [earlier[(mapping[k]['case_id'], mapping[k]['rep'])] for k in keys]
        n = [human[k] for k in keys]
        out['test_retest'][label] = {'n': len(keys), 'mean_earlier': st.mean(e), 'mean_now': st.mean(n),
                                     'exact_agreement': sum(a == b for a, b in zip(e, n)) / len(keys),
                                     'now_higher_equal_lower': [sum(b > a for a, b in zip(e, n)),
                                                                sum(b == a for a, b in zip(e, n)),
                                                                sum(b < a for a, b in zip(e, n))]}
    out['comments'] = {k: {'system': mapping[k]['system'], 'case_rep': f"{mapping[k]['case_id']} r{mapping[k]['rep']}",
                           'score': human[k], 'comment': c} for k, c in comments.items()}
    (HERE / 'reports').mkdir(exist_ok=True)
    (HERE / 'reports/human_summary.json').write_text(json.dumps(out, indent=1) + '\n')

    f = lambda x: f'{x:.2f}'
    md = ['# Human evaluation: summary', '',
          f"78 items scored (68 main = 17 positions x 4 systems; 10 repeated ChessGPT items). Scale 0-1. "
          f"Scale definition returned: {'no' if not any(scale_answers.values()) else 'yes'}.", '',
          '## Means and comparison with ChessGPT (17 positions, paired)', '',
          '| System | Human mean | vs ChessGPT diff [95% CI] | +/0/- | sign p | Wilcoxon p |', '|---|---|---|---|---|---|']
    for s in NARRATORS + ['pooled']:
        c = out['vs_chessgpt'][s]
        md.append(f"| {NAMES[s]} | {f(c['mean_a'])} | {c['mean_diff']:+.2f} [{c['ci95'][0]:+.2f}, {c['ci95'][1]:+.2f}] | "
                  f"{'/'.join(map(str, c['a_higher_ties_b_higher']))} | {c['sign_p']:.3g} | {c['wilcoxon_p']:.3g} |")
    md.append(f"| ChessGPT | {f(out['means']['chessgpt'])} | - | - | - | - |")
    md += ['', '## Narrator pairs', '', '| Pair | diff | +/0/- | Wilcoxon p |', '|---|---|---|---|']
    for k, c in out['narrator_pairs'].items():
        a, b = k.split(' - ')
        md.append(f"| {NAMES[a]} - {NAMES[b]} | {c['mean_diff']:+.2f} | {'/'.join(map(str, c['a_higher_ties_b_higher']))} | {c['wilcoxon_p']:.3g} |")
    md += ['', '## Geometric-fact vs fallback positions', '', '| Group | n | Llama | Gemma | DeepSeek | Pooled | ChessGPT | pooled-ChessGPT (+/0/-) |',
           '|---|---|---|---|---|---|---|---|']
    for g, v in out['geometric_vs_fallback'].items():
        m = v['means']
        c = v['pooled_vs_chessgpt']
        md.append(f"| {g} | {v['n_positions']} | {f(m['llama_3_3_70b'])} | {f(m['gemma_4_31b'])} | {f(m['deepseek_v4_flash'])} | "
                  f"{f(m['pooled'])} | {f(m['chessgpt'])} | {c['mean_diff']:+.2f} ({'/'.join(map(str, c['a_higher_ties_b_higher']))}) |")
    md += ['', '## Agreement with the GPT-OSS judge (same explanations)', '', '| Items | Metric | Spearman | perm p |', '|---|---|---|---|']
    for k, v in out['judge_agreement'].items():
        if 'spearman' in v:
            label, metric = k.rsplit('_', 1) if not k.endswith('value') else (k[:-len('_pedagogical_value')], 'pedagogical_value')
            md.append(f"| {label} | {metric} | {v['spearman']:.2f} | {v['perm_p']:.3g} |")
    t = out['test_retest']
    md += ['', '## Test-retest on 10 repeated ChessGPT items', '',
           f"Earlier mean {f(t['mean_earlier'])}, now {f(t['mean_now'])}; exact agreement {t['exact_agreement']:.0%}; "
           f"within 0.2: {t['within_0_2']:.0%}; mean |diff| {t['mean_abs_diff']:.2f}; Spearman {t['spearman']:.2f}."]
    for label in ('chessgpt_main_17', 'chessgpt_all_27'):
        v = t[label]
        md.append(f"All ChessGPT items were also in the earlier 200-item scoring. {label}: earlier mean {f(v['mean_earlier'])}, "
                  f"now {f(v['mean_now'])}; exact {v['exact_agreement']:.0%}; now higher/equal/lower "
                  f"{'/'.join(map(str, v['now_higher_equal_lower']))}.")
    (HERE / 'reports/human_summary.md').write_text('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
