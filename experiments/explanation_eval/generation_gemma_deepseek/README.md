# Gemma 4 31B and DeepSeek V4 Flash narrator generations

The proposed method's explanations from two more LLM narrators, Gemma 4 31B and DeepSeek V4
Flash, for the same 20 blocked-move cases × 10 reps as the Llama run in
`../generation_llama_chessgpt/`. This folder holds generations only; they were judged in
`../judge_gptoss/`.

The run was set up for four narrator models. Two of them are not in the paper (see
`../docs/DECISIONS.md`): Nemotron 3 Ultra was generated and then dropped (its generations are
not included), and GLM 5.3 Flash was never generated because thinking cannot be disabled on its
endpoint (OpenRouter: *"Reasoning is mandatory for this endpoint and cannot be disabled."*).
`manifest.json` still lists all four.

## What was run

Each model is called through OpenRouter and pinned to one endpoint with
`provider: {order: [tag], only: [tag], allow_fallbacks: false}`.

| key | model | pinned endpoint (host, quantization) | thinking | outcome |
|---|---|---|---|---|
| `deepseek_v4_flash` | `deepseek/deepseek-v4-flash` | `deepinfra/fp8` (DeepInfra, fp8) | off: `reasoning: {"enabled": false}` | 200/200 |
| `gemma_4_31b` | `google/gemma-4-31b-it` | `deepinfra/fp8` (DeepInfra, fp8) | off: `reasoning: {"enabled": false}` | 200/200 |

Settings shared with the Llama run:
- temperature 0.4;
- no `max_tokens` (neither endpoint required one);
- `usage: {include: true}`;
- case 032 is generated (it is excluded later, in the analysis).

For every record:
- the served provider was DeepInfra and the served model was the one requested;
- `finish_reason` was `stop`;
- `reasoning_tokens` was 0 and no reasoning text was returned;
- the billed cost matched the pinned endpoint's listed price.

The saved `text` is the response content with surrounding whitespace stripped. A leaked
`<think>` block would also be removed from `text` and counted in `think_blocks_stripped`, while
`raw_content` stays untouched. No such block occurred.

## Prompts: identical to the Llama run

`scripts/generate_narrators.py` rebuilds the prompts exactly as
`../generation_llama_chessgpt/scripts/generate_ours.py` does:
1. It extracts `PN`, `GEN_MODEL`, `GEN_SYSTEM`, `compute_facts` and `generate_explanation` from
   `../narrator/regenerate_final_explanations.py` with `ast`.
2. It runs them with a capturing `chat` stub. The module itself is never imported.
3. It uses the same row filter on `../cases/thesis_results_appendix.csv`, checked against
   `../cases/eval_cases.csv`.

On every run the script asserts that:
- the extracted segments equal the Llama run's frozen `narrator_prompt_extract.json`, and this
  folder's copy is byte-identical to it;
- all 20 (system, user) pairs are byte-identical to
  `../generation_llama_chessgpt/generations/narrator_prompts.json` and to the prompts and
  request messages in all 200 records of `../generation_llama_chessgpt/generations/ours.jsonl`.

The sha256 of each prompt and pair is in `generations/prompt_hashes.json`. The combined value
is `all_pairs_sha256 = 2873296fe725b91b9b75d42ee41a2e41a0561ce4ef9690d7c1d9ecd27a427050`.

## Safeguards during the run

- **Endpoint preflight:** before each run, a free endpoint listing checked the tag, provider,
  quantization, listed price and that `reasoning` is a supported parameter.
- **Served provider and model:** verified on every call from the response `provider` and
  `model` fields. A mismatch saves the record, flags it and stops that model.
- **Price check:** the billed `usage.cost` must equal the tokens times the pinned endpoint's
  listed price, within 2%; cached prompt tokens are priced at the listed cache-read price. This
  separates DeepInfra's several Gemma endpoints, which all report the provider `DeepInfra`.
- **Thinking off:** `reasoning_tokens` must be 0 or absent, with no reasoning text and no
  `<think>` block.
- **Retries:** only 429 and 5xx are retried, at most 3 attempts with backoff. 401, 402 and 403
  stop all calls. Completed records are never overwritten, a rerun resumes the missing
  (case, rep) cells, and empty content is never saved as a success.
- **Run config:** frozen per model in `generations/<key>_run_config.json`; the script refuses
  to mix configs.
- **Budget:** a cumulative ledger with a hard cap, and a worst-case reservation before each
  request.

## Differences from the Llama procedure

1. **Thinking off for all models.** Decided before any generation (the first plan was the
   provider default for DeepSeek).
2. **Gemma host.** DeepInfra was preferred. It has three Gemma 4 31B endpoints and none is
   bf16 (`deepinfra/turbo` fp4; `deepinfra/fp8`; `deepinfra/ultra` fp8, degraded at
   preflight). `deepinfra/fp8` was chosen as the highest-precision healthy one, and the billed
   prices confirm that it served every call.
3. **Pilots are separate from the 200.** Each pilot ran 2 cases × rep 1 (006, a geometric-fact
   case, and 009, a fallback case). The full 200 were then generated fresh. In the Llama run,
   the pilot records were part of the 200. The pilot records are not included.
4. **Concurrency:** up to 3 requests in flight per model; the Llama run made one request at a
   time. The request order is still rep-major.
5. **Extra record fields:** besides the Llama `ours.jsonl` schema, each record has
   `model_key`, `reasoning_setting`, `reasoning_param_sent`, `reasoning_tokens`,
   `reasoning_text_returned`, `reasoning_text_chars`, `think_blocks_stripped`,
   `cost_expected_from_pinned_price` and `cost_matches_pinned_price`. The run id is
   `narrators10x-<key>-v1`.
6. **Price-check fix.** During the Nemotron run the price check stopped on a false positive:
   DeepInfra had served part of the prompt from its cache at the lower cache-read price. The
   check was changed to price cached tokens at that price; no request setting changed. Gemma
   and DeepSeek had already finished under the earlier script version, which their run configs
   record, and the corrected check passes for all of their records.

## Observations on the texts

These are heuristic screens, not a chess check.
- Neither model produced empty texts, runs of repeated characters, refusals, non-Latin script
  or leaked reasoning, nothing over 3 sentences, and no castling token or move absent from the
  prompt. (The same screen finds two garbled `O-O-D` texts and one `!!!!` run in the Llama
  run.)
- **DeepSeek:** the shortest texts, mostly 2 sentences; uses em dashes (46 records).
- **Gemma:** always exactly 3 sentences and very uniform (31–49 words).

## Files

```
scripts/common.py                  paths, transport, endpoint pinning, ledger, price check
scripts/generate_narrators.py      prompt build and identity check (--check), pilot and paid run (--run)
generations/<key>.jsonl            200 records per model
generations/<key>_run_config.json  frozen run config per model
generations/narrator_prompts.json, narrator_prompt_extract.json, prompt_hashes.json
manifest.json                      record of the run (paths in the old folder layout)
```

## Reproduce

From the repository root, after `uv sync`:

```
cd experiments/explanation_eval/generation_gemma_deepseek/scripts && uv run python generate_narrators.py --check
```

This makes no network call: it rebuilds the 20 prompts, runs the identity checks above and
prints a dry-run request body per model. The paid mode (`--model <key> --run`) is kept as the
record of how the generations were made and is not meant to be re-run.
