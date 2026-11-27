"""Build the blinded human-scoring workbook for the human reviewer (no network, no model calls).

Sample: for each of the 17 analysis positions (032 excluded; 001/039 and 033/037 merged),
one explanation from each system (Llama-3.3-70B, Gemma-4-31B, DeepSeek-V4-Flash, ChessGPT),
with a randomly drawn rep per (position, system) -> 68 items. Plus 10 ChessGPT items that the
reviewer already scored (4 non-zero, 6 zero earlier scores; not in the main 68), used only to
check scoring consistency -> 78 items, shuffled, anonymous IDs H01..H78.

Outputs (human-eval/):
  Human_Evaluation_Blinded_Explanations.xlsx   sent to the reviewer
  mapping_sealed.json                          DO NOT SEND: item -> system/case/rep
  selection.json                               seeds and the drawn sample (no system labels)
Run with a Python that has openpyxl, e.g. a scratch venv.
"""
import csv
import hashlib
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
CV = HERE.parent
PAPER = CV / 'cases'                       # was .../paper (held eval_cases.csv)

SEED = 2026092801
SOURCES = {
    'llama_3_3_70b': CV / 'generation_llama_chessgpt/generations/ours.jsonl',
    'gemma_4_31b': CV / 'generation_gemma_deepseek/generations/gemma_4_31b.jsonl',
    'deepseek_v4_flash': CV / 'generation_gemma_deepseek/generations/deepseek_v4_flash.jsonl',
    'chessgpt': CV / 'generation_llama_chessgpt/generations/chessgpt.jsonl',
}
HUMAN_XLSX = CV / 'chessgpt_outputs/Human Evaluation of Explanations.xlsx'
EVAL_CASES = PAPER / 'eval_cases.csv'
POSITIONS = [['001', '039'], ['002'], ['003'], ['004'], ['005'], ['006'], ['007'], ['009'], ['010'],
             ['027'], ['031'], ['033', '037'], ['034'], ['035'], ['036'], ['038'], ['047']]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load(system, path):
    out = {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        text = r['clean_text'] if system == 'chessgpt' else r['text']
        out[(r['case_id'], r['rep'])] = {'text': text.strip(), 'prompt_file': r.get('prompt_file')}
    return out


def human_scores(chessgpt):
    """The reviewer's earlier 0-1 scores of the 200 ChessGPT responses (first sheet of HUMAN_XLSX)."""
    import openpyxl
    ws = openpyxl.load_workbook(HUMAN_XLSX, read_only=True, data_only=True).worksheets[0]
    by_prompt = {v['prompt_file']: case for (case, rep), v in chessgpt.items()}
    scores = {}
    for row in range(2, 22):
        case = by_prompt[ws[f'A{row}'].value]
        for i, col in enumerate('BCDEFGHIJK'):
            scores[(case, i + 1)] = float(ws[f'{col}{row}'].value)
    return scores


def main():
    import openpyxl
    import math
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    rng = random.Random(SEED)
    data = {s: load(s, p) for s, p in SOURCES.items()}
    cases = {r['Test ID']: r for r in csv.DictReader(EVAL_CASES.open())}
    human = human_scores(data['chessgpt'])

    items = []
    for pos in POSITIONS:
        case = rng.choice(pos)
        for system in SOURCES:
            rep = rng.randint(1, 10)
            items.append({'system': system, 'case_id': case, 'rep': rep, 'position': '+'.join(pos), 'role': 'main'})
    used = {(i['case_id'], i['rep']) for i in items if i['system'] == 'chessgpt'}
    eligible = [k for k in human if k[0] != '032' and k not in used]
    nonzero = sorted(k for k in eligible if human[k] > 0)
    zero = sorted(k for k in eligible if human[k] == 0)
    repeat = rng.sample(nonzero, 4) + rng.sample(zero, 6)
    for case, rep in repeat:
        pos = next('+'.join(p) for p in POSITIONS if case in p)
        items.append({'system': 'chessgpt', 'case_id': case, 'rep': rep, 'position': pos,
                      'role': 'consistency_check', 'earlier_human_score': human[(case, rep)]})
    rng.shuffle(items)
    for n, it in enumerate(items, 1):
        it['item_id'] = f'H{n:02d}'
        it['text'] = data[it['system']][(it['case_id'], it['rep'])]['text']
        assert it['text'], it

    wb = openpyxl.Workbook()
    ins = wb.active
    ins.title = 'Instructions'
    lines = [
        'Human evaluation of chess move explanations',
        '',
        'Each row on the "Scoring" sheet is one explanation of why a chess engine rejected a considered move',
        'and played another move from the same starting position. There are 78 explanations in random order;',
        'they come from different systems and carry no labels. Please do not try to guess the source.',
        '',
        'For each row, please enter a score from 0 to 1 in the "Score (0-1)" column, using the same scale you',
        'used for the earlier evaluation of 200 explanations. An optional comment can go in the last column.',
        'The "Board" column links to the starting position on lichess.org for convenience.',
        '',
        'Please also describe your scale below, so that it can be reported in the paper:',
    ]
    for r, t in enumerate(lines, 1):
        ins.cell(row=r, column=1, value=t)
    ins['A1'].font = Font(bold=True, size=13)
    ins['A13'], ins['A14'], ins['A15'] = 'What does a score of 1 mean?', 'What does a score of 0 mean?', 'How are intermediate scores assigned?'
    for c in ('B13', 'B14', 'B15'):
        ins[c].fill = PatternFill('solid', fgColor='FFF2CC')
    ins.column_dimensions['A'].width = 110
    ins.column_dimensions['B'].width = 90
    for r in (13, 14, 15):
        ins.row_dimensions[r].height = 45
        ins.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical='top')

    ws = wb.create_sheet('Scoring')
    head = ['Item', 'Starting position (FEN)', 'Board', 'Side to move', 'Considered (rejected) move',
            'Selected move', 'Engine rule', 'Explanation', 'Score (0-1)', 'Comment']
    ws.append(head)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for it in items:
        c = cases[it['case_id']]
        fen = c['Starting FEN']
        side = 'White' if fen.split()[1] == 'w' else 'Black'
        url = 'https://lichess.org/analysis/standard/' + fen.replace(' ', '_')
        ws.append([it['item_id'], fen, 'open board', side, c['Considered Move'], c['Selected Move'],
                   c['Blocked By'], it['text'], None, None])
        link = ws.cell(row=ws.max_row, column=3)
        link.hyperlink, link.font = url, Font(color='0563C1', underline='single')
    widths = [7, 46, 11, 11, 14, 12, 24, 80, 11, 30]
    for i, w in enumerate(widths):
        ws.column_dimensions['ABCDEFGHIJ'[i]].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
        row[8].fill = PatternFill('solid', fgColor='FFF2CC')
        # Excel does not auto-fit rows on open: set a height that shows all wrapped text.
        lines = max(math.ceil(len(str(row[7].value or '')) / 72), math.ceil(len(str(row[1].value or '')) / 42), 1)
        ws.row_dimensions[row[0].row].height = 15 * lines + 4
    dv = DataValidation(type='decimal', operator='between', formula1='0', formula2='1', allow_blank=True,
                        showErrorMessage=True, errorTitle='Score out of range',
                        error='Please enter a number between 0 and 1 (use a decimal point, e.g. 0.5).')
    ws.add_data_validation(dv)
    dv.add(f'I2:I{ws.max_row}')
    ws.freeze_panes = 'B2'
    out = HERE / 'Human_Evaluation_Blinded_Explanations.xlsx'
    wb.save(out)

    mapping = {it['item_id']: {k: it[k] for k in ('system', 'case_id', 'rep', 'position', 'role')}
               | ({'earlier_human_score': it['earlier_human_score']} if 'earlier_human_score' in it else {})
               for it in items}
    (HERE / 'mapping_sealed.json').write_text(json.dumps(mapping, indent=1) + '\n')
    (HERE / 'selection.json').write_text(json.dumps({
        'seed': SEED, 'n_items': len(items), 'n_main': 68, 'n_consistency_check': 10,
        'rule': 'per position: one case (random if merged); per system: random rep; plus 4 non-zero + 6 zero '
                'earlier-scored ChessGPT items not in the main set, 032 excluded; shuffled',
        'source_sha256': {k: sha(v) for k, v in SOURCES.items()} | {'human_xlsx': sha(HUMAN_XLSX),
                                                                     'eval_cases': sha(EVAL_CASES)},
        'workbook_sha256': sha(out)}, indent=1) + '\n')
    counts = {}
    for it in items:
        counts[(it['system'], it['role'])] = counts.get((it['system'], it['role']), 0) + 1
    print(out, len(items), counts)


if __name__ == '__main__':
    main()
