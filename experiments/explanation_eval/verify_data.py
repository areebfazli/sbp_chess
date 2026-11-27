"""Check the shipped data files against the sha256 hashes recorded in the frozen records. No network.

The records (the three study manifests, the corrected-evidence manifest, the human-review
selection and a few generated reports that hash their inputs) were written before the files were
moved into this repository, so their keys are old absolute paths or paths in the old folder
layout. OLD_LAYOUT maps them to the current layout.

Each recorded hash is reported as one of:
  matched      the shipped file has the recorded hash
  edited       personal names were removed from the file after the freeze (NAMES_REMOVED_AFTER_FREEZE);
               the file must then have the hash recorded there instead
  not shipped  the file is not in this repository (never shipped, or deliberately removed)
  skipped      a script (.py) or markdown (.md) hash: out of scope (scripts and docs were edited
               after the runs, for paths, dead code and names)
  MISMATCH     the shipped file differs from its recorded hash

  python verify_data.py            # exit status 1 only if a shipped data file differs
  python verify_data.py --verbose  # also list every matched / not shipped / skipped entry
"""
import hashlib
import json
import posixpath
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # experiments/explanation_eval (was chessgpt-verification)

# Old location (relative to the old chessgpt-verification/ folder) -> current location; first match wins.
OLD_LAYOUT = [('repeated-10x/', 'generation_llama_chessgpt/'), ('narrators-10x/', 'generation_gemma_deepseek/'),
              ('gptoss-full/', 'judge_gptoss/'), ('human-eval/', 'human_review/'),
              ('test results/', 'chessgpt_outputs/'), ('inputs/FirstRun.d/', 'cases/chessgpt_prompts/'),
              ('inputs/', 'cases/'), ('api-review-v2/', 'evidence/corrected/'), ('evidence/', 'evidence/original/'),
              ('scripts/build_evidence', 'evidence/build_evidence'), ('scripts/', 'judge_rubric/'),
              ('reviews/', 'judge_rubric/reviews/'), ('reports/', 'judge_rubric/reports/'),
              ('DECISIONS.md', 'docs/DECISIONS.md'), ('PROTOCOL.md', 'docs/PROTOCOL.md'),
              ('PROTOCOL_ADDENDUM.md', 'docs/PROTOCOL_ADDENDUM.md'), ('README.md', 'docs/README.md')]
OLD_ROOT = re.compile(r'^(?:.*/)?chessgpt-verification/')      # absolute or 'paper/...' prefix of the old folder
OLD_NARRATOR = re.compile(r'^(?:.*/)?thesis_project/(?P<name>[^/]+)$')
OLD_EVAL_CASES = re.compile(r'^(?:.*/)?paper/eval_cases\.csv$')
TOP_FOLDERS = ('repeated-10x/', 'narrators-10x/', 'gptoss-full/', 'human-eval/')

# Keys whose value is a file hash but whose name is not a path.
LABELS = {
    'appendix_sha256': 'cases/thesis_results_appendix.csv',
    'eval_cases_sha256': 'cases/eval_cases.csv',
    'eval_cases': 'cases/eval_cases.csv',
    'prompt_hashes_sha256': 'generation_gemma_deepseek/generations/prompt_hashes.json',
    'source_csv_sha256': 'chessgpt_outputs/Results10Repetitions.csv',
    'xlsx_sha256': 'chessgpt_outputs/Results10Repetitions.xlsx',
    'human_xlsx': 'chessgpt_outputs/Human Evaluation of Explanations.xlsx',
    'evidence_sha256': 'evidence/corrected/evidence.json',
    'source_engine_evidence_sha256': 'evidence/original/engine_evidence.json',
    'llama_narrator_prompts_json_sha256': 'generation_llama_chessgpt/generations/narrator_prompts.json',
    'llama_ours_jsonl_sha256': 'generation_llama_chessgpt/generations/ours.jsonl',
    'llama_3_3_70b': 'generation_llama_chessgpt/generations/ours.jsonl',
    'gemma_4_31b': 'generation_gemma_deepseek/generations/gemma_4_31b.jsonl',
    'deepseek_v4_flash': 'generation_gemma_deepseek/generations/deepseek_v4_flash.jsonl',
    'chessgpt': 'generation_llama_chessgpt/generations/chessgpt.jsonl',
    'workbook_sha256': 'human_review/Human_Evaluation_Blinded_Explanations.xlsx',
    # script hashes recorded under a label (skipped like every .py)
    'prompt_source_sha256': 'narrator/regenerate_final_explanations.py',
    'generate_ours_sha256': 'generation_llama_chessgpt/scripts/generate_ours.py',
    'generate_narrators_sha256': 'generation_gemma_deepseek/scripts/generate_narrators.py',
    'common_sha256': 'common.py',
}

# (record file, old folder its relative keys are relative to, labels used in that record)
RECORDS = [
    ('judge_gptoss/manifest.json', 'gptoss-full/', ()),
    ('generation_llama_chessgpt/manifest.json', 'repeated-10x/',
     ('appendix_sha256', 'eval_cases_sha256', 'prompt_source_sha256', 'generate_ours_sha256', 'common_sha256')),
    ('generation_gemma_deepseek/manifest.json', 'narrators-10x/', ()),
    ('evidence/corrected/manifest.json', 'api-review-v2/', ()),
    ('human_review/selection.json', 'human-eval/',
     ('llama_3_3_70b', 'gemma_4_31b', 'deepseek_v4_flash', 'chessgpt', 'human_xlsx', 'eval_cases', 'workbook_sha256')),
    ('generation_llama_chessgpt/generations/ours_run_config.json', 'repeated-10x/',
     ('appendix_sha256', 'eval_cases_sha256', 'prompt_source_sha256', 'generate_ours_sha256', 'common_sha256')),
    *((f'generation_gemma_deepseek/generations/{m}_run_config.json', 'narrators-10x/',
       ('appendix_sha256', 'eval_cases_sha256', 'prompt_hashes_sha256', 'prompt_source_sha256',
        'generate_narrators_sha256', 'common_sha256')) for m in ('gemma_4_31b', 'deepseek_v4_flash')),
    ('generation_gemma_deepseek/generations/prompt_hashes.json', 'narrators-10x/',
     ('llama_narrator_prompts_json_sha256', 'llama_ours_jsonl_sha256', 'prompt_source_sha256')),
    ('generation_llama_chessgpt/generations/chessgpt_import_report.json', 'repeated-10x/',
     ('source_csv_sha256', 'xlsx_sha256')),
    ('judge_gptoss/packets/build_report.json', 'gptoss-full/', ('evidence_sha256',)),
    ('evidence/corrected/evidence.json', 'api-review-v2/', ('source_engine_evidence_sha256',)),
]

# Personal names were removed from these files after the freeze; they are otherwise unchanged.
# - The two workbooks: only the author metadata (creator, last-modified-by, saved-from folder) was
#   cleared; every cell is unchanged.
# - The import report and the Llama manifest: the JSON key that named the human reviewer was renamed;
#   in the manifest, the author's name in one amendment note and the home-directory prefix of the
#   recorded paths were also removed.
# The recorded hashes are of the old bytes; the current bytes must have the hash given here.
NAMES_REMOVED_AFTER_FREEZE = {
    'chessgpt_outputs/Human Evaluation of Explanations.xlsx':
        'dca2c7c8aeef715dacc5e768557d1d221b5ff0bcfe2701607242eda24d07da63',
    'chessgpt_outputs/Results10Repetitions.xlsx':
        '40afc58d4972ecee154c68c252b3147a4814cd7d4db0e8d4c8a31d9a96cbe0b5',
    'generation_llama_chessgpt/generations/chessgpt_import_report.json':
        '900daef4c06e0b26b70ae86081513de17d6e584dc93eb169512cfd9f0d58b3fc',
    'generation_llama_chessgpt/manifest.json':
        '70561b2c36ee1f7c263728e2d7ff9a44149bbac38c0891d09e8f5c8347aa285c',
}

HEX64 = re.compile(r'^[0-9a-f]{64}$')
PATHLIKE = re.compile(r'/|\.(?:json|jsonl|csv|xlsx|txt|log|py|md)$')


def current_path(key, base):
    """Map a recorded key (old absolute path, old-layout relative path or record-relative path) to
    a path relative to this folder."""
    m = OLD_NARRATOR.match(key)
    if m:
        return ('narrator/' if m['name'].endswith('.py') else 'cases/') + m['name']
    if OLD_EVAL_CASES.match(key):
        return 'cases/eval_cases.csv'
    if OLD_ROOT.match(key):
        rest = OLD_ROOT.sub('', key)
    elif key.startswith(TOP_FOLDERS):
        rest = key
    else:
        rest = posixpath.normpath(base + key)
    for old, new in OLD_LAYOUT:
        if rest.startswith(old):
            return new + rest[len(old):]
    return rest


def entries(obj, base, labels, trail=()):
    """(json key path, recorded key, current path, recorded hash) for every file hash in a record."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and HEX64.match(v):
                if k in labels:
                    yield trail + (k,), k, LABELS[k], v
                elif PATHLIKE.search(k):
                    yield trail + (k,), k, current_path(k, base), v
            else:
                yield from entries(v, base, labels, trail + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from entries(v, base, labels, trail + (i,))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    verbose = '--verbose' in sys.argv[1:]
    counts = {'matched': 0, 'edited': 0, 'not shipped': 0, 'skipped': 0, 'MISMATCH': 0}
    lines = []
    for record, base, labels in RECORDS:
        data = json.loads((HERE / record).read_text())
        for trail, key, path, digest in entries(data, base, labels):
            target = HERE / path
            if path.endswith(('.py', '.md')):
                status = 'skipped'
            elif not target.is_file():
                status = 'not shipped'
            else:
                now = sha(target)
                if now == digest:
                    status = 'matched'
                elif NAMES_REMOVED_AFTER_FREEZE.get(path) == now:
                    status = 'edited'
                else:
                    status = 'MISMATCH'
            counts[status] += 1
            if verbose or status in ('MISMATCH', 'edited'):
                note = ' (names removed after freeze)' if status == 'edited' else ''
                lines.append(f'{status:11} {path}{note}  [{record}: {key}]')
    print('\n'.join(lines))
    checked = counts['matched'] + counts['edited'] + counts['not shipped'] + counts['MISMATCH']
    print(f"data hashes checked {checked}: matched {counts['matched']}, names removed after freeze "
          f"{counts['edited']}, not shipped {counts['not shipped']}, mismatched {counts['MISMATCH']}; "
          f"skipped (.py/.md) {counts['skipped']}")
    return 1 if counts['MISMATCH'] else 0


if __name__ == '__main__':
    sys.exit(main())
