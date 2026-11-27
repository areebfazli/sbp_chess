"""Shared code for the full GPT-OSS-120B judging (chessgpt-verification/gptoss-full).

Lineage: repeated-10x/scripts/common.py (Luna study) -> narrators-10x/judge-subset/scripts/common.py
(paths) -> narrators-10x/judge-subset-gptoss/scripts/common.py (GPT-OSS judge config, waiting
reserve) -> this copy. Changes here: the path block (ROOT = gptoss-full), the judge host
(AkashML bf16, recorded in judge_host.json) and the 0.50 USD cap. judge_body, transport,
validation hooks, provider verification and error handling are unchanged. No network request on import; the API key is never printed or saved.
"""
import fcntl
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # .../explanation_eval/judge_gptoss (was gptoss-full)
CV = ROOT.parent                                     # .../experiments/explanation_eval (was chessgpt-verification)
PAPER = CV / 'cases'                                 # was .../paper (only eval_cases.csv was read from it)
REPO = CV.parents[1]                                 # repository root (optional .env)
LLAMA = CV / 'generation_llama_chessgpt'             # Llama + ChessGPT generations (read-only)
NARR = CV / 'generation_gemma_deepseek'              # narrator generations (read-only)
SCRIPTS = ROOT / 'scripts'
GEN = NARR / 'generations'
PACKETS = ROOT / 'packets'
REVIEWS = ROOT / 'reviews'
REPORTS = ROOT / 'reports'
LEDGER = ROOT / 'ledger.jsonl'
RUN_LOG = ROOT / 'run.log'
MANIFEST = ROOT / 'manifest.json'
LOCK = ROOT / '.paid_run.lock'
HOST_FILE = ROOT / 'judge_host.json'

# ---- read-only reused inputs -------------------------------------------------
EVAL_CASES = PAPER / 'eval_cases.csv'
TEST_RESULTS = CV / 'chessgpt_outputs'
HUMAN_XLSX = TEST_RESULTS / 'Human Evaluation of Explanations.xlsx'
FIRST_AUDIT = CV / 'judge_rubric'                    # was chessgpt-verification/{scripts,reviews,reports}
OLD_RUN_REVIEWS = FIRST_AUDIT / 'run_reviews.py'
EVIDENCE_V2 = CV / 'evidence/corrected/evidence.json'

CASE_IDS = ['001', '002', '003', '004', '005', '006', '007', '009', '010', '027',
            '031', '032', '033', '034', '035', '036', '037', '038', '039', '047']
EXCLUDED_CASE = '032'                                  # Selected Move "None"
REPS = list(range(1, 11))


def rel(path):
    """Record label of a path; the labels keep the pre-move folder names used in the frozen records."""
    path = Path(path)
    for base, label in ((ROOT, 'gptoss-full'), (PAPER, 'paper'), (CV, 'explanation_eval')):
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
SESSION_BUDGET_USD = 0.50      # hard cap on cumulative booked cost of everything in ledger.jsonl
MAX_ATTEMPTS = 3               # per request; only 429/5xx are retried
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 600

JUDGE_HOSTS = {
    'akashml': {
        'key': 'gptoss120b_akashml_medium',
        'model': 'openai/gpt-oss-120b',
        'endpoint_tag': 'akashml/bf16',      # cheapest listed host (verified with the free endpoints GET)
        'provider_name': 'AkashML',
        'service_tier': None,
        'price_in_per_m': 0.03,
        'price_out_per_m': 0.17,
        'temperature': 0,
        'max_tokens': 16384,
        'reasoning_effort': 'medium',
    },
}


def _active_host():
    if HOST_FILE.exists():
        return json.loads(HOST_FILE.read_text())['host']
    return 'akashml'


ACTIVE_HOST = _active_host()
JUDGE = JUDGE_HOSTS[ACTIVE_HOST]


def judge_body(system, user):
    """Same request shape as the successful harder-model-test-openrouter screen."""
    return {
        'model': JUDGE['model'],
        'temperature': JUDGE['temperature'],
        'stream': False,
        'max_tokens': JUDGE['max_tokens'],
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
        'provider': {'order': [JUDGE['endpoint_tag']], 'only': [JUDGE['endpoint_tag']],
                     'allow_fallbacks': False, 'require_parameters': False},
        'reasoning': {'effort': JUDGE['reasoning_effort']},
        'usage': {'include': True},
    }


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
    if cfg.get('quantization') and e.get('quantization') != cfg['quantization']:
        raise StopStage(f"{cfg['model']}: endpoint quantization {e.get('quantization')!r} != {cfg['quantization']!r}")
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
    """Stop this stage (provider/model mismatch, non-retryable error, pilot check)."""


# ---- safe writers -----------------------------------------------------------------
_append_lock = threading.Lock()


def dumps_safe(obj, key, indent=None):
    text = json.dumps(obj, indent=indent, ensure_ascii=False)
    return text.replace(key, '[REDACTED]') if key and key in text else text


def save_new(path, obj, key=None):
    """Atomic write that never overwrites: os.link fails if the target exists."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f'.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_text(dumps_safe(obj, key, indent=2) + '\n')
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink()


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
    """Cumulative booked cost of every paid attempt of this study (all scripts), in
    ledger.jsonl. Before each request the worst-case cost is reserved, so the cap
    cannot be crossed even if a request is billed at its maximum."""

    def __init__(self, cap=SESSION_BUDGET_USD):
        self.cap = cap
        self.spent = ledger_spent()
        self.reserved = 0.0
        self.lock = threading.Lock()

    def reserve(self, amount):
        with self.lock:
            if self.spent + amount > self.cap:
                raise BudgetStop(f'budget guard: spent ${self.spent:.6f} + next worst case ${amount:.6f} '
                                 f'> cap ${self.cap:.2f}')
        while True:                      # wait for in-flight reservations to settle
            with self.lock:
                if self.spent + amount > self.cap:
                    raise BudgetStop(f'budget guard: spent ${self.spent:.6f} + next worst case ${amount:.6f} '
                                     f'> cap ${self.cap:.2f}')
                if self.spent + self.reserved + amount <= self.cap:
                    self.reserved += amount
                    return
            time.sleep(2)

    def settle(self, reserved, entry):
        with self.lock:
            self.reserved -= reserved
            self.spent += float(entry['cost_usd'])
            append_jsonl(LEDGER, entry)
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
            ledger.settle(worst, {'timestamp_utc': stamp(), 'stage': stage, 'id': ident,
                                  'attempt': attempt + attempt_offset, 'http_status': status,
                                  'generation_id': gen_id, 'cost_usd': cost, 'cost_source': source})
            out.update(cost_usd=cost, cost_source=source, attempt=attempt + attempt_offset)
            if status == 200 and isinstance(response, dict) and response.get('choices'):
                return out, attempt
            if not out['detail'] and response is not None:
                out['detail'] = json.dumps(response)[:2500]
            append_jsonl(err_path, {'stage': stage, 'id': ident, 'attempt': attempt + attempt_offset,
                                    'http_status': status, 'detail': out['detail'], 'raw_response': response,
                                    'response_headers': out['headers'], 'request': body,
                                    'timestamp_request_utc': out['timestamp_request_utc'],
                                    'timestamp_response_utc': out['timestamp_response_utc'],
                                    'latency_seconds': out['latency_seconds'], 'cost_usd': cost}, key)
        finally:
            if not settled:      # local failure/interrupt: outcome unknown, book the worst case
                settled = True
                ledger.settle(worst, {'timestamp_utc': stamp(), 'stage': stage, 'id': ident,
                                      'attempt': attempt + attempt_offset, 'http_status': None,
                                      'generation_id': None, 'cost_usd': worst,
                                      'cost_source': 'interrupted_booked_worst_case'})
        err_obj = response.get('error') if isinstance(response, dict) else None
        body_code = err_obj.get('code') if isinstance(err_obj, dict) else None
        log(f'{stage} {ident} attempt {attempt + attempt_offset} failed: http={status} {out["detail"][:300]}')
        if status in (401, 402, 403) or body_code in (401, 402, 403):
            raise BudgetStop(f'HTTP {status} (body code {body_code}): auth/credit/key limit; stopping all calls')
        retryable = (status is not None and (status == 429 or 500 <= status <= 599)) or \
                    (isinstance(body_code, int) and (body_code == 429 or 500 <= body_code <= 599))
        if not retryable:
            if status is None:
                return None, 'transport error (not retried; re-run to resume)'
            raise StopStage(f'{stage} {ident}: non-retryable HTTP {status}; stopping this stage')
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
