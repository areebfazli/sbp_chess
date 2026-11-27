"""Shared code for the Gemma 4 31B and DeepSeek V4 Flash (10x) generation run.

Copied from ../repeated-10x/scripts/common.py (the completed, read-only Llama run)
and adapted:
  * ROOT is narrators-10x/; the Llama folder is only read.
  * One config per narrator model (NARRATORS), each pinned to one OpenRouter
    endpoint tag with fallbacks disabled.
  * No judge: this folder makes generation calls only.
  * Ledger.reserve() waits (instead of stopping) when only in-flight
    reservations block a request; it still stops when spent + worst case > cap.
  * Hard budget cap USD 0.40 for everything in this folder's ledger.jsonl.
  * An extra check that the billed cost matches the pinned endpoint's listed
    price (distinguishes endpoint variants of the same provider).

This module makes no network request on import. Nothing here prints or saves
the API key.
"""
import fcntl
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # .../explanation_eval/generation_gemma_deepseek (was narrators-10x)
CV = ROOT.parent                                     # .../experiments/explanation_eval (was chessgpt-verification)
PAPER = CV / 'cases'                                 # was .../paper (only eval_cases.csv was read from it)
TP = CV / 'narrator'                                 # was thesis_project (regenerate_final_explanations.py)
REPO = CV.parents[1]                                 # repository root (optional .env)
LLAMA = CV / 'generation_llama_chessgpt'             # completed Llama run (read-only)
SCRIPTS = ROOT / 'scripts'
GEN = ROOT / 'generations'
ENDPOINTS = GEN / 'endpoints'
LEDGER = ROOT / 'ledger.jsonl'
RUN_LOG = ROOT / 'run.log'
LOCK = ROOT / '.paid_run.lock'

# ---- read-only reused inputs -------------------------------------------------
REGEN_SRC = TP / 'regenerate_final_explanations.py'
APPENDIX = CV / 'cases/thesis_results_appendix.csv'
APPENDIX_SHA256 = '527350d41e95e79502355e4cc719e24a7fb8ef00f1d9a274ee3c50bc13b25371'   # both copies at generation time
EVAL_CASES = PAPER / 'eval_cases.csv'
LLAMA_PROMPTS = LLAMA / 'generations/narrator_prompts.json'
LLAMA_EXTRACT = LLAMA / 'generations/narrator_prompt_extract.json'
LLAMA_OURS = LLAMA / 'generations/ours.jsonl'

CASE_IDS = ['001', '002', '003', '004', '005', '006', '007', '009', '010', '027',
            '031', '032', '033', '034', '035', '036', '037', '038', '039', '047']
FALLBACK_CASES = ['009', '027', '032', '038', '047']   # no geometric fact -> fallback text
REPS = list(range(1, 11))


def rel(path):
    """Record label of a path; the labels keep the pre-move folder names used in the frozen records."""
    path = Path(path)
    for base, label in ((ROOT, 'narrators-10x'), (PAPER, 'paper'), (TP, 'thesis_project'), (CV, 'explanation_eval')):
        try:
            return label + '/' + str(path.relative_to(base))
        except ValueError:
            continue
    return str(path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


# ---- models / transport -------------------------------------------------------
BASE_URL = 'https://openrouter.ai/api/v1'
CHAT_URL = BASE_URL + '/chat/completions'
ENV_PATH = REPO / '.env'      # optional; the environment is used when the key is not in it
KEY_NAME = 'OPENROUTER_API_KEY'
SESSION_BUDGET_USD = 0.40      # hard cap on cumulative booked cost of everything in this folder's ledger.jsonl
MAX_ATTEMPTS = 3               # per request; only 429/5xx are retried
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 600
TEMPERATURE = 0.4              # as in regenerate_final_explanations.generate_explanation (and the Llama run)

# Prices are the live listed per-million prices of the pinned endpoint (checked
# again before every run by pinned_endpoint()). Thinking is OFF for both
# narrators (user decision, 2026-09-26, which replaced "provider default" for
# DeepSeek before any generation was made). reasoning=None would mean
# the `reasoning` parameter is not sent.
NARRATORS = {
    'deepseek_v4_flash': {
        'key': 'deepseek_v4_flash',
        'model': 'deepseek/deepseek-v4-flash',
        'endpoint_tag': 'deepinfra/fp8',
        'provider_name': 'DeepInfra',
        'quantization': 'fp8',
        'price_in_per_m': 0.09,
        'price_out_per_m': 0.18,
        'price_cache_read_per_m': 0.018,   # listed input_cache_read (None = not listed)
        'temperature': TEMPERATURE,
        'max_tokens': None,
        'reasoning': {'enabled': False},
        'reasoning_setting': 'off (reasoning: {"enabled": false})',
        'thinking_must_be_off': True,
    },
    'gemma_4_31b': {
        'key': 'gemma_4_31b',
        'model': 'google/gemma-4-31b-it',
        # DeepInfra hosts Gemma 4 31B with three endpoints and none is bf16:
        # deepinfra/turbo (fp4), deepinfra/fp8 (fp8, status 0) and deepinfra/ultra
        # (fp8, status -2 = degraded at preflight). deepinfra/fp8 is the highest
        # precision healthy DeepInfra endpoint. (novita/bf16 exists but the rule
        # was: DeepInfra if it hosts the model, else Novita.)
        'endpoint_tag': 'deepinfra/fp8',
        'provider_name': 'DeepInfra',
        'quantization': 'fp8',
        'price_in_per_m': 0.13,
        'price_out_per_m': 0.38,
        'price_cache_read_per_m': None,   # listed input_cache_read (None = not listed)
        'temperature': TEMPERATURE,
        'max_tokens': None,
        'reasoning': {'enabled': False},
        'reasoning_setting': 'off (reasoning: {"enabled": false})',
        'thinking_must_be_off': True,
    },
}


def narrator_body(cfg, system, user):
    """Same request shape as the Llama run (repeated-10x narrator_body), per model;
    `reasoning` is added only when the model config sets it."""
    body = {
        'model': cfg['model'],
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
        'temperature': cfg['temperature'],
        'stream': False,
        'provider': {'order': [cfg['endpoint_tag']], 'only': [cfg['endpoint_tag']],
                     'allow_fallbacks': False},
        'usage': {'include': True},
    }
    if cfg.get('max_tokens') is not None:
        body['max_tokens'] = cfg['max_tokens']
    if cfg.get('reasoning') is not None:
        body['reasoning'] = cfg['reasoning']
    return body


def worst_case_cost(cfg, body, completion_cap):
    """Upper bound for one request: generous prompt bound (2 chars/token) + full completion cap."""
    prompt_bound = len(json.dumps(body['messages'])) // 2 + 100
    return (prompt_bound * cfg['price_in_per_m'] + completion_cap * cfg['price_out_per_m']) / 1e6


def fetch_endpoints(model_id, timeout=30):
    """Free, unauthenticated metadata GET. Never sends the API key."""
    import requests
    r = requests.get(f'{BASE_URL}/models/{model_id}/endpoints', timeout=timeout)
    r.raise_for_status()
    return r.json()


def pinned_endpoint(cfg):
    live = fetch_endpoints(cfg['model'])
    hits = [e for e in live['data']['endpoints'] if e['tag'] == cfg['endpoint_tag']]
    if len(hits) != 1:
        raise StopStage(f"{cfg['model']}: endpoint tag {cfg['endpoint_tag']!r} not found exactly once")
    e = hits[0]
    if e['provider_name'] != cfg['provider_name']:
        raise StopStage(f"{cfg['model']}: endpoint provider {e['provider_name']!r} != {cfg['provider_name']!r}")
    pin, pout = float(e['pricing']['prompt']) * 1e6, float(e['pricing']['completion']) * 1e6
    if abs(pin - cfg['price_in_per_m']) > 1e-9 or abs(pout - cfg['price_out_per_m']) > 1e-9:
        raise StopStage(f"{cfg['model']}: live price {pin}/{pout} differs from configured "
                        f"{cfg['price_in_per_m']}/{cfg['price_out_per_m']}")
    live_cache = e['pricing'].get('input_cache_read')
    live_cache = float(live_cache) * 1e6 if live_cache is not None else None
    if (live_cache is None) != (cfg.get('price_cache_read_per_m') is None) or \
            (live_cache is not None and abs(live_cache - cfg['price_cache_read_per_m']) > 1e-9):
        raise StopStage(f"{cfg['model']}: live cache-read price {live_cache} differs from configured "
                        f"{cfg.get('price_cache_read_per_m')}")
    if cfg.get('quantization') and e.get('quantization') != cfg['quantization']:
        raise StopStage(f"{cfg['model']}: endpoint quantization {e.get('quantization')!r} != {cfg['quantization']!r}")
    if cfg.get('reasoning') is not None and 'reasoning' not in (e.get('supported_parameters') or []):
        raise StopStage(f"{cfg['model']}: endpoint does not list the `reasoning` parameter")
    return live, e


# ---- key ------------------------------------------------------------------------
def local_key():
    """Key from the repo-root .env if it has one, else from the environment (the .env wins: originally
    ~/.bashrc exported a different, dead key). No network."""
    from dotenv import dotenv_values
    return dotenv_values(ENV_PATH).get(KEY_NAME) or os.environ.get(KEY_NAME)


def load_key():
    """Key from local_key(), checked with the free GET /key. Returns (key, info); info holds no
    secret (limit, usage)."""
    import requests
    key = local_key()
    if not key:
        raise BudgetStop(f'{KEY_NAME} not found in {ENV_PATH} or the environment')
    r = requests.get(BASE_URL + '/key', headers={'Authorization': 'Bearer ' + key}, timeout=30)
    if r.status_code != 200:
        raise BudgetStop(f'GET /key returned HTTP {r.status_code}')
    data = r.json().get('data') or {}
    info = {'limit': data.get('limit'), 'usage': data.get('usage'),
            'limit_remaining': data.get('limit_remaining'), 'is_free_tier': data.get('is_free_tier'),
            'checked_utc': stamp()}
    return key, info


# ---- errors ---------------------------------------------------------------------
class BudgetStop(Exception):
    """Stop ALL paid calls (budget cap, 401/402/403, key problem)."""


class StopStage(Exception):
    """Stop this model (provider/model mismatch, non-retryable error, pilot check)."""


# ---- safe writers -----------------------------------------------------------------
_append_lock = threading.Lock()


def dumps_safe(obj, key, indent=None):
    text = json.dumps(obj, indent=indent, ensure_ascii=False)
    return text.replace(key, '[REDACTED]') if key and key in text else text


def append_jsonl(path, obj, key=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = dumps_safe(obj, key).replace('\n', ' ')
    with _append_lock, path.open('a') as f:
        f.write(line + '\n')
        f.flush()
        os.fsync(f.fileno())


def write_once(path, text):
    """Write a derived file; if it exists it must be identical (frozen)."""
    path = Path(path)
    if path.exists():
        if path.read_text() != text:
            raise StopStage(f'{rel(path)} exists with different content; refusing to overwrite')
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


def make_logger(key=None):
    lock = threading.Lock()

    def log(msg):
        line = f'{stamp()} {msg}'
        if key:
            line = line.replace(key, '[REDACTED]')
        with lock:
            print(line, flush=True)
            with RUN_LOG.open('a') as f:
                f.write(line + '\n')
    return log


def acquire_run_lock():
    """Only one paid process at a time (shared ledger)."""
    fh = LOCK.open('w')
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise BudgetStop('another paid run holds ' + str(LOCK)) from None
    return fh


# ---- spend ledger -------------------------------------------------------------------
def ledger_spent():
    return sum(float(e.get('cost_usd') or 0) for e in read_jsonl(LEDGER))


class Ledger:
    """Cumulative booked cost of every paid attempt in this folder, in ledger.jsonl.
    Before each request the worst-case cost is reserved, so the cap cannot be
    crossed even if every in-flight request is billed at its maximum. If only the
    other in-flight reservations block a request, it waits for them to settle;
    if spent + this worst case alone exceeds the cap, it stops everything."""

    def __init__(self, cap=SESSION_BUDGET_USD):
        self.cap = cap
        self.spent = ledger_spent()
        self.reserved = 0.0
        self.cond = threading.Condition()

    def reserve(self, amount):
        with self.cond:
            while True:
                if self.spent + amount > self.cap:
                    raise BudgetStop(f'budget guard: spent ${self.spent:.6f} + next worst case ${amount:.6f} '
                                     f'> cap ${self.cap:.2f}')
                if self.spent + self.reserved + amount <= self.cap:
                    self.reserved += amount
                    return
                self.cond.wait(timeout=5)

    def settle(self, reserved, entry):
        with self.cond:
            self.reserved -= reserved
            self.spent += float(entry['cost_usd'])
            append_jsonl(LEDGER, entry)
            self.cond.notify_all()
            if self.spent > self.cap:
                raise BudgetStop(f'budget guard: cumulative cost ${self.spent:.6f} exceeds ${self.cap:.2f}')


def usage_cost(cfg, usage):
    if isinstance(usage, dict) and isinstance(usage.get('cost'), (int, float)):
        return float(usage['cost']), 'reported'
    if isinstance(usage, dict) and isinstance(usage.get('prompt_tokens'), int) \
            and isinstance(usage.get('completion_tokens'), int):
        return (usage['prompt_tokens'] * cfg['price_in_per_m']
                + usage['completion_tokens'] * cfg['price_out_per_m']) / 1e6, 'estimated_from_tokens'
    return None, 'missing'


def price_check(cfg, usage, rel_tol=0.02, abs_tol=2e-8):
    """Does the reported cost equal tokens x the pinned endpoint's listed price?
    Cached prompt tokens (usage.prompt_tokens_details.cached_tokens) are priced at the
    endpoint's listed input_cache_read price (fix after the first Nemotron full-run
    records, whose provider-side cache hits were billed at that price).
    Returns (ok: bool|None, expected_usd). None when cost or tokens are missing."""
    if not isinstance(usage, dict) or not isinstance(usage.get('cost'), (int, float)):
        return None, None
    pt, ct = usage.get('prompt_tokens'), usage.get('completion_tokens')
    if not isinstance(pt, int) or not isinstance(ct, int):
        return None, None
    cached = ((usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0)
    if cached and cfg.get('price_cache_read_per_m') is None:
        return False, None
    expected = ((pt - cached) * cfg['price_in_per_m'] + cached * (cfg.get('price_cache_read_per_m') or 0)
                + ct * cfg['price_out_per_m']) / 1e6
    ok = abs(float(usage['cost']) - expected) <= max(abs_tol, rel_tol * expected)
    return ok, expected


def lookup_generation(session, key, gen_id, tries=4):
    """Free, authenticated generation-metadata GET (not billed)."""
    last = None
    for i in range(tries):
        time.sleep(1.5 * (i + 1))
        r = session.get(BASE_URL + '/generation', params={'id': gen_id},
                        headers={'Authorization': 'Bearer ' + key}, timeout=30)
        last = r.status_code
        if r.ok:
            return (r.json().get('data') or {})
    return {'lookup_failed_http_status': last}


def verify_served(cfg, response, session=None, key=None):
    """Return (ok: bool|None, info). ok is False on any mismatch."""
    info = {'model_returned': response.get('model'), 'provider_returned': response.get('provider'),
            'service_tier_returned': response.get('service_tier'), 'provider_source': 'response'}
    provider = info['provider_returned']
    if provider is None and session is not None and response.get('id'):
        g = lookup_generation(session, key, response['id'])
        provider = g.get('provider_name')
        info.update(provider_source='generation_lookup', provider_returned=provider,
                    generation_lookup={k: g.get(k) for k in ('provider_name', 'model', 'total_cost',
                                                             'lookup_failed_http_status')})
    model_ok = info['model_returned'] is not None and str(info['model_returned']).startswith(cfg['model'])
    if provider is None:
        return None, info
    ok = model_ok and provider == cfg['provider_name']
    if cfg.get('service_tier') is not None:
        ok = ok and info['service_tier_returned'] == cfg['service_tier']
    return ok, info


def post_once(session, body, key):
    """One POST. Returns a dict with status/response/headers/detail/latency; never raises for HTTP."""
    import requests
    out = {'status': None, 'response': None, 'headers': {}, 'detail': '', 'maybe_billed': False,
           'timestamp_request_utc': stamp()}
    t0 = time.monotonic()
    try:
        r = session.post(CHAT_URL, data=json.dumps(body).encode(), timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                         headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    except requests.exceptions.ConnectTimeout as exc:
        out['detail'] = type(exc).__name__
    except requests.RequestException as exc:
        out['detail'] = type(exc).__name__
        out['maybe_billed'] = True
    else:
        out['status'] = r.status_code
        out['headers'] = {k: v for k, v in r.headers.items() if k.lower() != 'set-cookie'}
        try:
            out['response'] = r.json()
        except ValueError:
            out['detail'] = r.text.replace(key, '[REDACTED]')[:2500]
    out['latency_seconds'] = time.monotonic() - t0
    out['timestamp_response_utc'] = stamp()
    return out


def call(session, cfg, body, key, ledger, stage, ident, worst, err_path, log, attempt_offset=0):
    """POST with retries (429/5xx only, max MAX_ATTEMPTS, backoff + Retry-After).
    Every attempt is booked in the ledger; every failed attempt is appended to err_path.
    Returns (result_dict, attempt) for an HTTP-200 response with choices, or (None, reason)
    when the request is unavailable after retries / transport error.
    Raises BudgetStop on 401/402/403 or budget; StopStage on other non-retryable status."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        ledger.reserve(worst)
        settled = False
        try:
            out = post_once(session, body, key)
            response, status = out['response'], out['status']
            usage = response.get('usage') if isinstance(response, dict) else None
            cost, source = usage_cost(cfg, usage)
            if cost is None:
                if status == 200 or out['maybe_billed']:
                    cost, source = worst, 'unknown_booked_worst_case'
                else:
                    cost, source = 0.0, 'not_billed'
            gen_id = response.get('id') if isinstance(response, dict) else None
            settled = True
            ledger.settle(worst, {'timestamp_utc': stamp(), 'stage': stage, 'model_key': cfg['key'], 'id': ident,
                                  'attempt': attempt + attempt_offset, 'http_status': status,
                                  'generation_id': gen_id, 'cost_usd': cost, 'cost_source': source})
            out.update(cost_usd=cost, cost_source=source, attempt=attempt + attempt_offset)
            if status == 200 and isinstance(response, dict) and response.get('choices'):
                return out, attempt
            if not out['detail'] and response is not None:
                out['detail'] = json.dumps(response)[:2500]
            append_jsonl(err_path, {'stage': stage, 'model_key': cfg['key'], 'id': ident,
                                    'attempt': attempt + attempt_offset,
                                    'http_status': status, 'detail': out['detail'], 'raw_response': response,
                                    'response_headers': out['headers'], 'request': body,
                                    'timestamp_request_utc': out['timestamp_request_utc'],
                                    'timestamp_response_utc': out['timestamp_response_utc'],
                                    'latency_seconds': out['latency_seconds'], 'cost_usd': cost}, key)
        finally:
            if not settled:      # local failure/interrupt: outcome unknown, book the worst case
                settled = True
                ledger.settle(worst, {'timestamp_utc': stamp(), 'stage': stage, 'model_key': cfg['key'],
                                      'id': ident, 'attempt': attempt + attempt_offset, 'http_status': None,
                                      'generation_id': None, 'cost_usd': worst,
                                      'cost_source': 'interrupted_booked_worst_case'})
        err_obj = response.get('error') if isinstance(response, dict) else None
        body_code = err_obj.get('code') if isinstance(err_obj, dict) else None
        log(f'{stage} {cfg["key"]} {ident} attempt {attempt + attempt_offset} failed: http={status} '
            f'{out["detail"][:300]}')
        if status in (401, 402, 403) or body_code in (401, 402, 403):
            raise BudgetStop(f'HTTP {status} (body code {body_code}): auth/credit/key limit or refusal; '
                             f'stopping all calls')
        retryable = (status is not None and (status == 429 or 500 <= status <= 599)) or \
                    (isinstance(body_code, int) and (body_code == 429 or 500 <= body_code <= 599))
        if not retryable:
            if status is None:
                return None, 'transport error (not retried; re-run to resume)'
            raise StopStage(f'{stage} {cfg["key"]} {ident}: non-retryable HTTP {status}; stopping this model')
        if attempt == MAX_ATTEMPTS:
            return None, 'retries exhausted'
        wait = (20 if 429 in (status, body_code) else 10) * 2 ** (attempt - 1)
        ra = out['headers'].get('Retry-After') or out['headers'].get('retry-after')
        if ra:
            try:
                wait = max(wait, float(ra))
            except ValueError:
                pass
        time.sleep(min(120, wait) + random.uniform(0, 2))
    return None, 'unavailable'
