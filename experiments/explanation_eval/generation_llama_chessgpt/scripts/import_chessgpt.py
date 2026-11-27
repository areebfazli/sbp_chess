"""Import the 200 ChessGPT responses (20 cases x 10 reps) -> generations/chessgpt.jsonl.

Source (user's choice, 2026-09-26): `test results/Results10Repetitions.csv`, the
cleaned copy (UTF-8 with BOM, CRLF, header PROMPT,1..10, rows prompt2.txt..prompt21.txt).
The xlsx beside it is hashed for provenance and compared cell by cell (report only).

Cleaning follows the old pipeline (chessgpt-verification/scripts/run_reviews.py):
re.sub(r'<\\|endoftext\\|>?', '', text).strip().

No network. Writes generations/chessgpt.jsonl and generations/chessgpt_import_report.json
once; if they exist they must be identical (frozen). The report's two source path labels
(source_csv, xlsx_provenance) were recorded under the pre-move folder names, so they are not
compared; every other report value must be equal.
"""
import csv
import difflib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

import common as c

EOT_RE = r'<\|endoftext\|>?'
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


XLSX_SHA_AS_RECEIVED = '470e0ce4dd356f512a349f955ad3f18b5756bed3303ba75fb79ec1b223a0a927'
XLSX_SHA_SHIPPED = '40afc58d4972ecee154c68c252b3147a4814cd7d4db0e8d4c8a31d9a96cbe0b5'

def read_xlsx(path):
    """Minimal stdlib xlsx reader for sheet1: {(row, col_letter): text}."""
    z = zipfile.ZipFile(path)
    sst = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS):
            sst.append(''.join(t.text or '' for t in si.iter('{%s}t' % NS['m'])))
    cells = {}
    for row in ET.fromstring(z.read('xl/worksheets/sheet1.xml')).find('m:sheetData', NS).findall('m:row', NS):
        for cell in row.findall('m:c', NS):
            ref = cell.get('r')
            col = ''.join(ch for ch in ref if ch.isalpha())
            rnum = int(''.join(ch for ch in ref if ch.isdigit()))
            v = cell.find('m:v', NS)
            if cell.get('t') == 's' and v is not None:
                cells[(rnum, col)] = sst[int(v.text)]
            elif cell.get('t') == 'inlineStr':
                cells[(rnum, col)] = ''.join(t.text or '' for t in cell.iter('{%s}t' % NS['m']))
            else:
                cells[(rnum, col)] = v.text if v is not None else None
    return cells


def case_prompt_map():
    """case id -> prompt file, from inputs/FirstRun.d/Explanations.txt ('001, 2, prompt2.txt,...')."""
    out = {}
    for line in (c.FIRSTRUN / 'Explanations.txt').read_text().splitlines():
        cid, _, pfile, _ = [x.strip() for x in line.split(',', 3)]
        out[cid] = pfile
    return out


def main():
    raw = c.CHESSGPT_CSV.read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf'), 'expected UTF-8 BOM'
    text = raw.decode('utf-8-sig')
    rows = list(csv.reader(io.StringIO(text, newline='')))
    header, body = rows[0], [r for r in rows[1:] if any(x.strip() for x in r)]
    assert header == ['PROMPT'] + [str(i) for i in c.REPS], header
    assert len(body) == 20 and all(len(r) == 11 for r in body)
    prompt_files = [r[0] for r in body]
    assert prompt_files == [f'prompt{n}.txt' for n in range(2, 22)], prompt_files

    # Map rows to cases in order; cross-check against the old mapping and the prompt texts.
    cases = {r['Test ID']: r for r in csv.DictReader(c.EVAL_CASES.open(encoding='utf-8-sig'))}
    assert list(cases) == c.CASE_IDS
    pmap = case_prompt_map()
    mapping_checks = []
    for cid, pfile in zip(c.CASE_IDS, prompt_files):
        assert pmap[cid] == pfile, (cid, pmap[cid], pfile)
        ptxt = (c.FIRSTRUN / pfile).read_text()
        row = cases[cid]
        ok = (f"(FEN) {row['Starting FEN']}." in ptxt and f"SAN move {row['Considered Move']}," in ptxt
              and f"selected {row['Selected Move']}." in ptxt and row['Blocked By'] in ptxt)
        assert ok, f'prompt text of {pfile} does not match case {cid}'
        mapping_checks.append({'case_id': cid, 'prompt_file': pfile, 'fen_moves_rule_in_prompt': ok})

    # The workbook's author metadata (creator, last-modified-by, saved-from folder) was cleared before
    # publication; every cell is unchanged. Records and report keep the hash of the workbook as
    # received, which is the hash the frozen manifests record.
    assert c.sha(c.CHESSGPT_XLSX) == XLSX_SHA_SHIPPED, 'Results10Repetitions.xlsx is not the shipped workbook'
    csv_sha, xlsx_sha = c.sha(c.CHESSGPT_CSV), XLSX_SHA_AS_RECEIVED
    records, lines = [], []
    for cid, row in zip(c.CASE_IDS, body):
        for rep in c.REPS:
            raw_text = row[rep]
            clean = re.sub(EOT_RE, '', raw_text).strip()
            assert clean, f'empty ChessGPT text {cid} rep {rep}'
            rec = {'system': 'chessgpt', 'case_id': cid, 'prompt_file': row[0], 'rep': rep,
                   'raw_text': raw_text, 'clean_text': clean,
                   'has_eot_marker': '<|endoftext|>' in raw_text,
                   'has_partial_eot_marker': bool(re.search(EOT_RE, raw_text)) and '<|endoftext|>' not in raw_text,
                   'word_count': len(clean.split()), 'source_csv_sha256': csv_sha,
                   'source_xlsx_sha256_provenance': xlsx_sha}
            records.append(rec)
            lines.append(json.dumps(rec, ensure_ascii=False))
    assert len(records) == 200 and len({(r['case_id'], r['rep']) for r in records}) == 200
    leftovers = [(r['case_id'], r['rep']) for r in records if '<|' in r['clean_text'] or '|>' in r['clean_text']]

    # Provenance comparison with the xlsx (not used as the source).
    cells = read_xlsx(c.CHESSGPT_XLSX)
    cols = 'BCDEFGHIJK'
    diff = {'identical': 0, 'identical_after_newlines_to_spaces': 0, 'other_differences': []}
    for i, (cid, row) in enumerate(zip(c.CASE_IDS, body)):
        assert cells[(i + 2, 'A')] == row[0]
        for rep, col in zip(c.REPS, cols):
            x, y = cells[(i + 2, col)] or '', row[rep]
            if x == y:
                diff['identical'] += 1
            elif re.sub(r'\s*\n\s*', ' ', x).strip() == y.strip() or re.sub(r'\s+', ' ', x).strip() == re.sub(r'\s+', ' ', y).strip():
                diff['identical_after_newlines_to_spaces'] += 1
            else:
                xs, ys = re.sub(r'\s+', ' ', x).strip(), re.sub(r'\s+', ' ', y).strip()
                ops = [(tag, xs[i1:i2], ys[j1:j2]) for tag, i1, i2, j1, j2 in
                       difflib.SequenceMatcher(None, xs, ys, autojunk=False).get_opcodes() if tag != 'equal']
                diff['other_differences'].append({'case_id': cid, 'rep': rep, 'xlsx_vs_csv_edits': ops[:12],
                                                  'n_edits': len(ops)})
    xlsx_eot = sum('<|endoftext|>' in (cells[(i + 2, col)] or '') for i in range(20) for col in cols)

    no_eot = [r for r in records if not r['has_eot_marker']]
    report = {
        'source_csv': c.rel(c.CHESSGPT_CSV), 'source_csv_sha256': csv_sha,
        'xlsx_provenance': c.rel(c.CHESSGPT_XLSX), 'xlsx_sha256': xlsx_sha,
        'eot_regex': EOT_RE, 'records': len(records),
        'case_prompt_mapping': mapping_checks,
        'no_eot_marker_count': len(no_eot),
        'no_eot_marker': [{'case_id': r['case_id'], 'rep': r['rep'], 'word_count': r['word_count']} for r in no_eot],
        'partial_eot_marker_count': sum(r['has_partial_eot_marker'] for r in records),
        'marker_like_text_left_after_cleaning': leftovers,
        'xlsx_eot_marker_count': xlsx_eot,
        'xlsx_vs_csv': {'identical': diff['identical'],
                        'identical_after_whitespace_normalisation': diff['identical_after_newlines_to_spaces'],
                        'other_difference_count': len(diff['other_differences']),
                        'other_differences': diff['other_differences']},
        'word_count_mean': sum(r['word_count'] for r in records) / len(records),
        'settings_from_human_reviewer': {'model': 'Waterhorse/chessgpt-chat-v1', 'max_new_tokens': 128, 'do_sample': True,
                                         'temperature': 0.7, 'top_p': 0.7, 'top_k': 50,
                                         'return_dict_in_generate': True, 'seed': 'not recorded',
                                         'hardware': 'not recorded'},
    }
    c.write_once(c.GEN / 'chessgpt.jsonl', '\n'.join(lines) + '\n')
    report_path = c.GEN / 'chessgpt_import_report.json'
    if report_path.exists():
        labels = ('source_csv', 'xlsx_provenance')
        frozen = c.read_json(report_path)
        unlabelled = lambda d: {k: v for k, v in d.items() if k not in labels}
        if unlabelled(frozen) != unlabelled(json.loads(json.dumps(report))):
            raise c.StopStage(f'{c.rel(report_path)} exists with different content; refusing to overwrite')
    else:
        c.write_once(report_path, json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(f'{len(records)} ChessGPT records; no <|endoftext|> marker: {len(no_eot)} '
          f'(word counts {sorted(r["word_count"] for r in no_eot)}); xlsx cells identical {diff["identical"]}, '
          f'whitespace-only {diff["identical_after_newlines_to_spaces"]}, other {len(diff["other_differences"])}; '
          f'marker-like leftovers {leftovers}')


if __name__ == '__main__':
    sys.exit(main())
