"""Two independent anonymous AI audits; original sources and evidence are read-only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import re
import time

ROOT = Path(__file__).resolve().parents[1]  # experiments/explanation_eval (was chessgpt-verification)
REVIEWS = ROOT / 'judge_rubric/reviews'   # was chessgpt-verification/reviews; not shipped
INPUTS = [ROOT / 'cases/evaluation_scores_final_regenerated.csv', ROOT / 'cases/thesis_results_appendix.csv',
          ROOT / 'cases/chessgpt_prompts']   # what was in chessgpt-verification/inputs/ (minus previous_scores.jsonl)
MODELS = {'reviewer_1': 'openai/gpt-oss-120b', 'reviewer_2': 'qwen/qwen3.8-27b'}
SYSTEM = '''You are an anonymous chess-commentary auditor. Audit ONLY the supplied commentary against the chess-rule checks and finite Stockfish evidence. Do not infer which model wrote it. The recorded player's considered/rejected/selected moves describe its behavior, NOT proof its decision was objectively correct.
Distinguish: (a) deterministic legality, piece locations and attacks; (b) bounded engine evaluations and PVs; (c) claims unresolved by this evidence. A geometric attack is not proof of a forced material loss. A searched PV is not proof every move is forced. A centipawn score alone does not prove a material claim. The opponent may choose a different reply. The same-side geometric attackers map can describe defense, and an attack by a pinned piece is not necessarily a legal capture. Use legal-move lists for legality. Do not declare a claim false merely because it is missing from a PV. If checks conflict, flag unresolved instead of guessing. Assess concrete tactical claims and claims of safety/best/forced moves, not just whether the explanation repeats the player's rule. Check notation and auxiliary claims too. Credit correct partial information even if the main motif is omitted.
Faithfulness 1-5: 5 all substantive claims supported and qualified; 4 accurate core with minor issue; 3 mixed support with important omission or overstatement; 2 central claim contradicted or unsupported; 1 predominantly false or irrelevant.
Pedagogical Value 1-5: 5 accurate concrete clear explanation of both alternatives; 4 useful concrete explanation with minor gap; 3 understandable partial explanation; 2 vague or substantially misleading; 1 irrelevant or fundamentally misleading. These are automated ordinal ratings, not human learning results.
Extract the substantive claims with short exact quotes. Mark each supported, contradicted or unresolved and cite concrete supplied evidence. An omitted explanation is a coverage gap rather than a false statement. Do not repair or rewrite the commentary.
Return ONLY a JSON object: {"faithfulness": 1, "pedagogical_value": 1, "claims": [{"quote": "exact excerpt", "status": "supported|contradicted|unresolved", "evidence": "specific board fact or bounded engine evidence"}], "coverage_gaps": ["..."], "uncertainties": ["..."], "reasoning": "brief overall rationale"}.'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact(value):
    if isinstance(value, list):
        return [compact(x) for x in value]
    if not isinstance(value, dict):
        return value
    omit = {'pv_uci', 'time_seconds', 'seldepth', 'binary', 'binary_sha256'}
    out = {k: compact(v) for k, v in value.items() if k not in omit}
    if 'attacks_by_piece_square' in out:
        pieces = value['pieces']
        out['attacks_on_occupied_squares'] = {
            source: [target for target in targets if target in pieces]
            for source, targets in value['attacks_by_piece_square'].items()
            if any(target in pieces for target in targets)}
        del out['attacks_by_piece_square']
        out['pieces'] = ' '.join(square+':'+piece for square,piece in pieces.items())
    return out


def located(name):
    """source_hashes keys were recorded relative to the old chessgpt-verification/ folder."""
    if (ROOT / name).exists():
        return ROOT / name
    for old, new in (('inputs/FirstRun.d/', 'cases/chessgpt_prompts/'), ('inputs/', 'cases/'),
                     ('evidence/', 'evidence/original/'), ('PROTOCOL.md', 'docs/PROTOCOL.md')):
        if name.startswith(old):
            return ROOT / (new + name[len(old):])
    return ROOT / name


def prepare():
    frozen = REVIEWS / 'manifest.json'
    if frozen.exists():
        manifest = json.loads(frozen.read_text())
        assert manifest['models'] == MODELS and manifest['system_prompt'] == SYSTEM
        for name, expected in manifest['source_hashes'].items():
            assert digest(located(name)) == expected, 'Frozen source changed: '+name
        return manifest['requests']
    evidence_path = ROOT / 'evidence/original/engine_evidence.json'
    evidence = json.loads(evidence_path.read_text())
    assert not evidence.get('errors'), 'Engine evidence contains errors'
    cases = {r['test_id']: r for r in evidence['cases']}
    ours = {r['Test ID']: r for r in csv.DictReader((ROOT / 'cases/evaluation_scores_final_regenerated.csv').open())}
    theirs = {}
    for line in (ROOT / 'cases/chessgpt_prompts/Explanations.txt').read_text().splitlines():
        i, _, _, text = line.split(',', 3)
        theirs[i.strip()] = re.sub(r'<\|endoftext\|>?', '', text).strip()
    assert set(ours) == set(theirs) and set(ours) <= set(cases) and len(ours) == 20
    entries = []
    for i in sorted(ours):
        ev = json.loads(json.dumps(cases[i]))
        # Original board already appears once; omit repeated identical before snapshots.
        for k in ('considered_evidence', 'selected_evidence'):
            ev.get(k, {}).pop('before', None)
        ev = compact(ev)
        for system, text in [('ours', ours[i]['Regenerated Explanation']), ('chessgpt', theirs[i])]:
            user = json.dumps({'engine_settings': compact(evidence['engine']),
                              'evidence_interpretation': evidence.get('interpretation', {}),
                              'chess_evidence': ev, 'commentary_to_audit': text}, separators=(',', ':'))
            entries.append({'test_id': i, 'system': system, 'user': user})
    random.Random(2026091404).shuffle(entries)
    for j, item in enumerate(entries):
        item['anonymous_id'] = f'A{j+1:03}'
    sources = sorted(x for p in INPUTS for x in ([p] if p.is_file() else p.rglob('*'))) + [evidence_path, ROOT / 'docs/PROTOCOL.md']
    manifest = {'models': MODELS, 'temperature': 0, 'max_completion_tokens': 3072,
                'system_prompt': SYSTEM, 'requests': entries,
                'source_hashes': {str(p.relative_to(ROOT)): digest(p) for p in sources if p.is_file()}}
    path = REVIEWS / 'manifest.json'
    if path.exists():
        assert json.loads(path.read_text()) == manifest, 'Evidence/protocol/inputs changed; do not mix runs'
    else:
        path.write_text(json.dumps(manifest, indent=2))
    return entries


def validate(raw):
    stripped = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip())
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        # Known serialization defect: model omits the closing claims-list bracket.
        # Repair syntax only; preserve all words, statuses and numeric ratings.
        repaired = re.sub(r'}\s*,(\s*"coverage_gaps"\s*:)', r'}],\1', stripped, count=1)
        if repaired != stripped:
            try:
                value = json.loads(repaired)
                value['serialization_repair'] = 'Inserted missing closing claims-list bracket before coverage_gaps'
                return validate(json.dumps(value))
            except (ValueError, AssertionError, KeyError, TypeError):
                pass
        decoder = json.JSONDecoder()
        value = None
        for match in re.finditer(r'\{', stripped):
            try:
                trial, _ = decoder.raw_decode(stripped[match.start():])
                if 'faithfulness' in trial:
                    value = trial
                    break
            except (ValueError, TypeError):
                pass
        if value is None:
            raise ValueError('No JSON review')
    for metric in ['faithfulness', 'pedagogical_value']:
        assert type(value[metric]) is int and 1 <= value[metric] <= 5
    assert isinstance(value['claims'], list) and isinstance(value['uncertainties'], list)
    assert isinstance(value['coverage_gaps'], list) and isinstance(value['reasoning'], str)
    for claim in value['claims']:
        assert claim['status'] in ['supported', 'contradicted', 'unresolved']
        assert isinstance(claim['quote'], str) and isinstance(claim['evidence'], str)
    return value


def run_one(name, tasks, key):
    from openai import OpenAI, APIStatusError, APIConnectionError, APITimeoutError
    client = OpenAI(api_key=key, base_url='https://api.groq.com/openai/v1', timeout=150, max_retries=0)
    path = REVIEWS / f'{name}.jsonl'
    old = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    done = {r['anonymous_id'] for r in old}
    assert len(done) == len(old)
    response_limit = 1000 if name == 'reviewer_2' else 3072
    effective_system = SYSTEM + ('\nKeep the complete JSON response below 700 tokens. Use one short evidence sentence per claim and include every required field.' if name == 'reviewer_2' else '')
    order = list(tasks)
    random.Random(20260914 if name == 'reviewer_1' else 20260915).shuffle(order)
    for task in order:
        if task['anonymous_id'] in done:
            continue
        for attempt in range(8):
            result = None
            try:
                response = client.chat.completions.create(model=MODELS[name], temperature=0,
                    max_completion_tokens=response_limit,
                    messages=[{'role': 'system', 'content': effective_system}, {'role': 'user', 'content': task['user']}])
                result = response.model_dump()
                message = result['choices'][0]['message']
                raw = message.get('content') or message.get('reasoning') or ''
                review = validate(raw)
                record = {**task, 'reviewer': name, 'model': MODELS[name], 'review': review,
                          'max_completion_tokens': response_limit,
                          'effective_system_prompt': effective_system,
                          'raw_response': result, 'timestamp_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
                with path.open('a') as out:
                    out.write(json.dumps(record) + '\n')
                done.add(task['anonymous_id'])
                print(f'{name}: {len(done)}/40', flush=True)
                break
            except APIStatusError as error:
                if error.status_code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(f'{name} HTTP {error.status_code}: ' + error.response.text[:1500].replace(key, '[REDACTED]')) from None
                failure = {'http_status': error.status_code,
                           'detail': error.response.text[:1500].replace(key, '[REDACTED]')}
                retry = re.search(r'try again in ([0-9.]+)s', error.response.text)
                delay = min(60, max(2, float(retry.group(1))+1)) if retry else 45
            except (APIConnectionError, APITimeoutError):
                failure = {'error': 'connection_or_timeout'}
                delay = 15
            except (ValueError, AssertionError, KeyError, TypeError):
                failure = {'error': 'invalid_review_structure', 'raw_response': result}
                delay = 5
            with (REVIEWS / f'{name}_failed_attempts.jsonl').open('a') as out:
                out.write(json.dumps({'anonymous_id': task['anonymous_id'], 'attempt': attempt+1, **failure}) + '\n')
            if attempt == 7:
                raise RuntimeError(f'{name} failed for {task["anonymous_id"]}; resume saved run')
            time.sleep(delay)
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    tasks = prepare()
    print('Prepared 40 anonymous evidence-supported requests for each of two reviewers.', flush=True)
    if args.run:
        from dotenv import dotenv_values
        key = os.environ.get('GROQ_API_KEY') or dotenv_values(ROOT.parents[1] / '.env').get('GROQ_API_KEY')
        if not key:
            raise RuntimeError('Groq credential unavailable')
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run_one, name, tasks, key) for name in MODELS]
            for future in futures:
                future.result()


if __name__ == '__main__':
    main()
