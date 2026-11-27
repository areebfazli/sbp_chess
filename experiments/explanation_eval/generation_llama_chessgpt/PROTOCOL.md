# Repeated-generation (10x) explanation study: review protocol

> **Note on the judge.** This protocol was written and frozen for a judge, `openai/gpt-6-luna`
> (GPT-6 Luna), that was later replaced by `openai/gpt-oss-120b`, as recorded in
> `../docs/DECISIONS.md`. The judge run in the paper is described in `../judge_gptoss/README.md`.
> The material, packets, blinding, validation and the analysis plan below are what the
> gpt-oss-120b judging used, extended from two systems to four (the three narrators and
> ChessGPT); the analysis is implemented by `../judge_gptoss/scripts/summarize.py` and
> `analyze.py`. The "Judge" section and the amendment record the replaced setup. The GPT-6 Luna
> packets, reviews, runner scripts and the separate planning notes are not included in this
> repository.

The protocol was frozen, by sha256 in `manifest.json`, before the first review call. The
review runner refused to run if the protocol, the packets, the rubric or the runner changed.

## Material under review

- **Cases:** the 20 blocked-move cases of `../cases/eval_cases.csv` (001–007, 009, 010, 027,
  031–039, 047). Case 032 (selected move `None`) is generated and reviewed but excluded from
  every analysis.
- **Ours:** 200 explanations (20 cases × 10 reps) from `meta-llama/llama-3.3-70b-instruct`
  through OpenRouter, pinned to Novita's bf16 endpoint (`novita/bf16`, fallbacks disabled).
  Temperature is 0.4 and no `max_tokens` is sent, as in the original single-generation run. The
  prompts are verbatim from `../narrator/regenerate_final_explanations.py`: `GEN_SYSTEM`, the
  user template in `generate_explanation`, and the facts from `compute_facts` including its
  fallback sentence. The functions are extracted with `ast` and the module is never run. The 20
  old explanations are not reused. The generated text is the response content with surrounding
  whitespace stripped, as the original `chat()` did. Output: `generations/ours.jsonl`
  (`scripts/generate_ours.py`).
- **ChessGPT:** 200 responses from `../chessgpt_outputs/Results10Repetitions.csv`, the cleaned
  CSV chosen by the author. Its rows prompt2..prompt21 map in order to the 20 cases, and the
  mapping is checked against `../cases/chessgpt_prompts/`. `<|endoftext|>` is stripped with the
  old regex `<\|endoftext\|>?`, then whitespace is stripped. The 15 responses with no
  end-of-text marker are flagged, not dropped. Generation settings, from the human reviewer:
  chessgpt-chat-v1, max_new_tokens=128, do_sample=True, temperature=0.7, top_p=0.7, top_k=50.
  Seed and hardware were not recorded. Output: `generations/chessgpt.jsonl` and
  `generations/chessgpt_import_report.json` (`scripts/import_chessgpt.py`).

## Packets and blinding

- The packets are shuffled with a fixed seed and given anonymous IDs. The mapping from ID to
  system, case and rep is sealed in a separate file that the review runner never reads; it is
  joined only by the analysis, after scoring. (For this study: 400 packets P001–P400, seed
  2026092601. For the paper's judging: 800 packets F001–F800, seed 2026092608, in
  `../judge_gptoss/packets/`; its 400 Llama and ChessGPT packets are byte-identical to
  P001–P400.)
- The packets contain no system labels, no end-of-text markers and no model or provider names,
  and this is checked for each packet. Blinding is still partial, because the systems write in
  different styles.
- **User message:** the same structure and encoding that the final run of the first audit's
  `../judge_rubric/run_reviews.py` sent: `engine_settings`, `evidence_interpretation`,
  `chess_evidence` (with the repeated `before` boards removed and `compact()` applied),
  `commentary_to_audit`, then the lossless board/material delta encoding and the
  space-separated list encoding with their two notes (`old_protocol.build_user()`). Byte-for-byte
  parity with the 20 old packets of the first audit was verified before the run. As in the old
  packets, `chess_evidence.test_id` is kept. It identifies the position, not the system.
- **Evidence:** the corrected `../evidence/corrected/evidence.json`, whose sha256 is checked
  against `../evidence/corrected/manifest.json`. It has the same schema as
  `../evidence/original/engine_evidence.json`. Every `engine_initial` entry and every legal
  `engine_after_move` entry is the last completed non-bound estimate from the saved Stockfish
  UCI log. This replaces the nine former successor score bounds and the initial MultiPV bound
  entries. Stockfish is not re-run.
- **Removed:** `explicit_line_checks`. These were hand-picked for claims in the old
  explanations and would leak information about other texts into the new packets. No automatic
  replacement check is added.

## Judge (replaced; see the note at the top)

- `openai/gpt-6-luna` through OpenRouter, pinned to the OpenAI standard tier, with
  `allow_fallbacks: false` and `require_parameters: false`; `temperature: 0` sent (the pinned
  endpoint ignored it), `max_tokens: 16384`, `reasoning: {effort: "medium"}`.
- The system prompt is `SYSTEM` from `../judge_rubric/run_reviews.py`, verbatim. Each packet
  gets its own fresh conversation. The gpt-oss-120b judging kept this, the validation below and
  the per-packet loop unchanged.
- Every response is checked for the returned provider, service tier and model. On a mismatch
  the record is saved and flagged, and the run stops.
- **Validation:** `finish_reason` must be `stop`. The content, after stripping any code fences,
  must be exactly one JSON object with:
  - `faithfulness` and `pedagogical_value`, each an integer from 1 to 5;
  - `claims`, a list of `{quote, status ∈ supported|contradicted|unresolved, evidence}`;
  - `coverage_gaps` and `uncertainties` as lists;
  - `reasoning` as a string.

  Content is never repaired. An invalid response is re-requested up to 2 more times, and every
  raw response is kept. Each claim `quote` is checked for being an exact substring of the
  audited commentary, with a whitespace- and case-normalised check as well. The mismatch rate is
  reported, and a mismatch does not cause rejection.
- **Transport:** HTTP 429 and 5xx responses are retried with backoff, at most 3 attempts. HTTP
  401, 402 and 403 stop all calls. Any other non-retryable status stops the stage. Completed
  records are never overwritten, and a rerun resumes.
- **Budget:** a cumulative cost ledger with a hard cap; a worst-case reservation is made before
  each request.

## Pilot, then full run

The pilot reviews 4 packets: 2 ours and 2 ChessGPT, from 4 different cases (032 excluded),
chosen with seed 2026092602. They are checked for validity, scores, quotes, provider and tier,
tokens, cost and latency. The full run covers all packets. Pilot reviews are part of the full
set and are not repeated.

**Stop conditions:**
- the served model, provider or tier is wrong;
- more than 5% of reviews are still invalid after retries;
- an input hash changes;
- the budget is reached.

## Analysis (per judge and per metric)

1. Average the reps within each case and system. Then average the duplicate-FEN cases 001/039
   and 033/037 within their position, verified from the FEN strings, and exclude 032. This
   gives **17 positions**.
2. Report the mean for ours and for ChessGPT, the paired difference (ours − ChessGPT) per
   position with its mean and median, and the counts of positions where ours is higher, tied or
   lower.
3. Run an exact two-sided sign test and an exact Wilcoxon signed-rank test. For the Wilcoxon
   test, zeros are dropped, ties get average ranks, and the full sign-flip distribution is
   enumerated. Holm adjustment is applied across the 4 tests of each analysis block (2 metrics ×
   2 tests).
4. Report a 95% percentile bootstrap CI of the mean paired difference, from 10,000 resamples of
   positions (seed 2026092603).
5. **Consistency:** for each system, the within-position SD across reps. This is the SD within
   each case, averaged within the position.
6. **Sensitivity analyses** (each with its own Holm family; exploratory):
   1. exclude the ChessGPT responses that have no end-of-text marker;
   2. case level, 19 cases, with no FEN merge;
   3. rep 1 only, shown next to the earlier single-generation results (a different judge and
      evidence, so descriptive only);
   4. exclude our outputs that contain a degenerate run of 5 or more identical punctuation
      characters. This is a provider artefact seen in the generation pilot.
7. **Human agreement:** Spearman ρ between the human reviewer's 0–1 scores
   (`../chessgpt_outputs/Human Evaluation of Explanations.xlsx`, ChessGPT only) and the judge's
   Faithfulness and Pedagogical Value, on the 200 responses and at the level of the 17
   positions. The p-value comes from 10,000 permutations (seed 2026092604). The human scores
   are mostly 0 and have no recorded rubric, so ρ is limited by ties.

The results describe this curated set under one automated judge. They are not population
guarantees and are not human learning outcomes.

## Amendment 2026-09-26: reasoning effort medium

Before the full review, the author changed the judge's reasoning effort from `high` to
`medium`, for cost and speed: in a 4-packet side test, medium cost about half as much per
review as high, and on a 24-item screen it scored the same as high on board facts and evidence
scope. The 4 high-effort pilot reviews were archived and not used in any analysis (not
included). All packets, including the 4 pilot packets, were reviewed with effort `medium`.
Nothing else changed: model, provider pin, rubric, packets, evidence, blinding and analysis
plan are the same. The gpt-oss-120b judging also uses effort `medium`.
