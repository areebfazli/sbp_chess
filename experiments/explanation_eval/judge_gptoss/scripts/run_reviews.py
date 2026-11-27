"""Per-packet review loop of the judge (used by full_judge.py `pilot` and `run`).

Copied from the earlier openai/gpt-6-luna runner; only the review loop is kept here (its own
packet loading, freeze check and command line were for that earlier study). full_judge.py sets
JUDGE_DIR, ERRORS and INVALID for the active host. It never reads packets/mapping_sealed.json
(the judge and the runner stay blind).

Per packet: one fresh conversation, the old rubric SYSTEM verbatim, the packet as the
user message. A completed HTTP-200 response that is not a valid review (not a JSON
object with integer 1-5 scores, claims list, etc., or finish_reason != stop) is
re-requested up to 2 more times; every raw response is kept. After 3 invalid
responses the packet is closed as invalid (not re-requested on resume).
"""
import json
import re

import common as c

JUDGE_DIR = c.REVIEWS / c.JUDGE['key']
ERRORS = JUDGE_DIR / 'http_errors.jsonl'
INVALID = JUDGE_DIR / 'invalid_attempts.jsonl'
MAX_CONTENT_ATTEMPTS = 3          # first request + up to 2 re-requests for invalid content
STATUSES = ['supported', 'contradicted', 'unresolved']


def validate(raw, finish_reason, commentary):
    """Strict: no content repair. Returns (review, quote_check); raises ValueError."""
    if finish_reason != 'stop':
        raise ValueError(f'finish_reason={finish_reason!r}')
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError('empty content')
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip())
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f'invalid JSON: {exc}') from None
    if not isinstance(value, dict):
        raise ValueError('not a JSON object')
    for metric in ('faithfulness', 'pedagogical_value'):
        if type(value.get(metric)) is not int or not 1 <= value[metric] <= 5:
            raise ValueError(f'{metric} not an integer 1-5: {value.get(metric)!r}')
    if not isinstance(value.get('claims'), list):
        raise ValueError('claims is not a list')
    for field in ('coverage_gaps', 'uncertainties'):
        if not isinstance(value.get(field), list):
            raise ValueError(f'{field} is not a list')
    if not isinstance(value.get('reasoning'), str):
        raise ValueError('reasoning is not a string')
    for claim in value['claims']:
        if not isinstance(claim, dict) or claim.get('status') not in STATUSES \
                or not isinstance(claim.get('quote'), str) or not isinstance(claim.get('evidence'), str):
            raise ValueError(f'malformed claim: {str(claim)[:200]}')
    norm = lambda s: re.sub(r'\s+', ' ', s).strip().casefold()
    per = []
    for claim in value['claims']:
        q = claim['quote']
        per.append({'quote': q, 'exact_substring': q in commentary,
                    'normalised_substring': norm(q) in norm(commentary)})
    n = len(per)
    quote_check = {'claims': n, 'exact_matches': sum(p['exact_substring'] for p in per),
                   'normalised_matches': sum(p['normalised_substring'] for p in per),
                   'exact_mismatch_rate': (sum(not p['exact_substring'] for p in per) / n) if n else None,
                   'per_claim': per}
    return value, quote_check


def prior_invalid(ident):
    return [r for r in c.read_jsonl(INVALID) if r['anonymous_id'] == ident]


def review_one(session, packet, system, key, ledger, log, cap_tokens):
    ident = packet['anonymous_id']
    path = JUDGE_DIR / f'{ident}.json'
    body = c.judge_body(system, packet['user'])
    if path.exists():
        assert c.read_json(path)['request'] == body, f'{path} was made with a different request'
        return 'cached'
    commentary = json.loads(packet['user'])['commentary_to_audit']
    worst = c.worst_case_cost(c.JUDGE, body, cap_tokens)
    attempts = prior_invalid(ident)
    t_start = c.stamp()
    while len(attempts) < MAX_CONTENT_ATTEMPTS:
        offset = len(attempts) * c.MAX_ATTEMPTS
        out, info = c.call(session, c.JUDGE, body, key, ledger, 'review', ident, worst, ERRORS, log, attempt_offset=offset)
        if out is None:
            return f'unavailable: {info}'
        resp = out['response']
        choice = resp['choices'][0]
        ok, served = c.verify_served(c.JUDGE, resp, session, key)
        usage = resp.get('usage') or {}
        att = {'anonymous_id': ident, 'content_attempt': len(attempts) + 1, 'http_attempt': out['attempt'],
               'raw_response': resp, 'response_headers': out['headers'], **served, 'provider_matches_pin': ok,
               'finish_reason': choice.get('finish_reason'), 'usage': usage,
               'reasoning_tokens': (usage.get('completion_tokens_details') or {}).get('reasoning_tokens'),
               'cost_usd': out['cost_usd'], 'cost_source': out['cost_source'],
               'timestamp_request_utc': out['timestamp_request_utc'],
               'timestamp_response_utc': out['timestamp_response_utc'], 'latency_seconds': out['latency_seconds']}
        try:
            review, quote_check = validate((choice.get('message') or {}).get('content'), choice.get('finish_reason'), commentary)
            att['validation_error'] = None
        except ValueError as exc:
            review, quote_check = None, None
            att['validation_error'] = str(exc)
        if ok is not True or review is None:
            c.append_jsonl(INVALID, {**att, 'reason': 'provider_not_verified' if ok is not True else 'invalid_review'}, key)
        attempts.append(att)
        if ok is not True:
            rec = final_record(ident, body, attempts, None, None, 'provider_not_verified', t_start)
            c.save_new(path, rec, key)
            raise c.StopStage(f'review {ident}: served by {served["provider_returned"]!r} tier '
                              f'{served["service_tier_returned"]!r} model {served["model_returned"]!r}; saved and flagged')
        if review is not None:
            rec = final_record(ident, body, attempts, review, quote_check, 'valid', t_start)
            c.save_new(path, rec, key)
            log(f'review {ident} saved: F={review["faithfulness"]} P={review["pedagogical_value"]} '
                f'claims={quote_check["claims"]} exact_quotes={quote_check["exact_matches"]} '
                f'tokens in/out/reasoning={usage.get("prompt_tokens")}/{usage.get("completion_tokens")}/'
                f'{att["reasoning_tokens"]} cost=${rec["cost_usd_total"]:.6f} latency={att["latency_seconds"]:.1f}s '
                f'provider={served["provider_returned"]} tier={served["service_tier_returned"]} content_attempts={len(attempts)}')
            return 'saved'
        log(f'review {ident}: invalid response (attempt {len(attempts)}): {att["validation_error"][:200]}')
    rec = final_record(ident, body, attempts, None, None, 'invalid_after_retries', t_start)
    c.save_new(path, rec, key)
    log(f'review {ident}: closed as INVALID after {len(attempts)} responses')
    return 'invalid'


def final_record(ident, body, attempts, review, quote_check, status, t_start):
    last = attempts[-1]
    return {'anonymous_id': ident, 'judge': c.JUDGE['key'], 'status': status,
            'model_requested': c.JUDGE['model'], 'model_returned': last.get('model_returned'),
            'provider_returned': last.get('provider_returned'), 'service_tier_returned': last.get('service_tier_returned'),
            'provider_matches_pin': last.get('provider_matches_pin'),
            'pinned': {k: c.JUDGE[k] for k in ('endpoint_tag', 'provider_name', 'service_tier')},
            'request': body, 'review': review, 'quote_check': quote_check,
            'content_attempts': len(attempts), 'attempts': attempts,
            'usage_last': last.get('usage'), 'cost_usd_total': sum(a['cost_usd'] for a in attempts),
            'latency_seconds_total': sum(a['latency_seconds'] for a in attempts),
            'timestamp_first_request_utc': attempts[0]['timestamp_request_utc'] if attempts else t_start,
            'timestamp_saved_utc': c.stamp()}
