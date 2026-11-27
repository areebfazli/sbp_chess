# gpt-oss-120b judging of 800 explanations

The judge run behind the paper's E2 results (Table `tab:paper-xai`). It follows
`../docs/DECISIONS.md`:
- `gpt-oss-120b` is the only judge.
- The narrators are Llama 3.3 70B, Gemma 4 31B and DeepSeek V4 Flash. There is no main
  narrator; the three are treated equally and pooled for the headline result.
- ChessGPT is the comparator.

## What is judged

| System | Source (read-only) | n |
|---|---|---|
| Llama 3.3 70B | `../generation_llama_chessgpt/generations/ours.jsonl` (`text`) | 200 |
| Gemma 4 31B | `../generation_gemma_deepseek/generations/gemma_4_31b.jsonl` (`text`) | 200 |
| DeepSeek V4 Flash | `../generation_gemma_deepseek/generations/deepseek_v4_flash.jsonl` (`text`) | 200 |
| ChessGPT | `../generation_llama_chessgpt/generations/chessgpt.jsonl` (`clean_text`) | 200 |

That is 20 cases × 10 reps per system. Case 032 is judged but excluded from the analysis.

## Packets

Built by `scripts/full_judge.py build` (`packets/`):
- **User message:** `old_protocol.build_user()` of the corrected evidence
  (`../evidence/corrected/evidence.json`, `explicit_line_checks` removed) and the explanation
  text. This is the encoding of the first audit and of the earlier GPT-6 Luna study (see
  `../generation_llama_chessgpt/PROTOCOL.md`). The 400 Llama and ChessGPT packets are
  byte-identical to that study's packets P001–P400 (`source_packet` in the mapping records the
  earlier id), and the Gemma and DeepSeek packets that already existed in the earlier subset
  runs were byte-identical too. Both were asserted when the packets were built; the earlier
  packets are not included.
- **Blinding:** the 800 packets were shuffled with seed 2026092608 and given anonymous IDs
  F001–F800. A leak check covers end-of-text markers and model and host names. The mapping is
  sealed in `packets/mapping_sealed.json`, which the review runner never reads; only the
  analysis joins it. `packets/build_report.json` records the checks, including the 15 ChessGPT
  responses without an end-of-text marker and the one Llama text with a degenerate character
  run.

## Judge

`openai/gpt-oss-120b` via OpenRouter:
- **Host:** pinned to AkashML (`akashml/bf16`), the cheapest listed host at the time, with
  `provider: {order: [tag], only: [tag], allow_fallbacks: false, require_parameters: false}`.
  The host is recorded in `judge_host.json` and `manifest.json`.
- **Settings:** temperature 0, `reasoning: {effort: "medium"}`, `max_tokens: 16384`,
  `usage: {include: true}`.
- **Rubric and validation:** the system prompt is `SYSTEM` from `../judge_rubric/run_reviews.py`
  (read by `scripts/old_protocol.py`). The validation (strict JSON, integer scores 1–5, the
  quote substring check, up to 2 re-requests on invalid output) and the per-packet loop are
  `scripts/run_reviews.py`, the same as in the earlier study.
- **Checked on every call:** the served provider and model, and the `finish_reason`.
- **Retries:** only 429 and 5xx are retried, with backoff.
- **Budget:** a hard cap of USD 0.50 on `ledger.jsonl`, which covers every attempt including
  the pilot (total USD 0.30).

**Pilot.** A 5-packet pilot (`packets/pilot_ids.json`, seed 2026092609) ran first, with a rule
to switch to another host if AkashML were refused or unusable. AkashML passed: all 5 reviews
were valid on the first attempt, served by AkashML as `openai/gpt-oss-120b` with
`finish_reason` stop, and the billed cost equalled the listed price. No host switch happened.
AkashML returned reasoning text on every review but reports `reasoning_tokens` as 0 for some of
them; this is a reporting quirk.

**Outcome.** 800 valid reviews in `reviews/gptoss120b_akashml_medium/F001.json`–`F800.json`.
Each file holds the request, every attempt with its raw response, and the parsed review.

## Scripts

```
scripts/common.py         paths, judge host config, transport, ledger, write-once helpers
scripts/full_judge.py     build | pilot | run  (pilot and run make paid calls only with --run)
scripts/run_reviews.py    per-packet review loop and strict validation
scripts/old_protocol.py   rubric (SYSTEM) and packet encoding, read from ../judge_rubric/run_reviews.py
scripts/summarize.py      statistics used by analyze.py (sign test, exact Wilcoxon, Holm, bootstrap, Spearman)
scripts/analyze.py        -> reports/summary.md and summary.json
scripts/integrity.py      -> reports/integrity.json
```

`manifest.json` was frozen before the first review call. It records the model, host and
settings, the seeds, and the hashes of the packets, scripts and inputs. Its paths use the old
folder layout, and the script hashes are history (the scripts were edited afterwards for paths
and dead code); `../verify_data.py` checks the data hashes.

## Reproduce

From the repository root, after `uv sync` (no network):

```
cd experiments/explanation_eval/judge_gptoss/scripts && uv run python analyze.py      # reports/summary.{md,json}
cd experiments/explanation_eval/judge_gptoss/scripts && uv run python integrity.py    # reports/integrity.json
cd experiments/explanation_eval/judge_gptoss/scripts && uv run python full_judge.py build   # rebuilds the packets; a no-op if identical
```

`analyze.py` and `integrity.py` rewrite their reports; the content is unchanged apart from the
`generated_utc` timestamp. `../README.md` maps each paper number to its section of
`reports/summary.md`.
