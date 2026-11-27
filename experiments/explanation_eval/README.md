# Explanation evaluation (E2 and E3)

This folder holds the data, scripts and reports behind the explanation results of the paper
(Section "Grounded explanation quality", Table `tab:paper-xai`).

**E2, explanation quality.** The suite has 50 curated positions, and 20 of them are cases in
which the engine recorded a blocked move. For each case, four systems wrote 10 explanations of
why the considered move was blocked and another move selected. Three are the proposed method
with different LLM narrators (Llama-3.3-70B, Gemma-4-31B, DeepSeek-V4-Flash); the fourth is
ChessGPT. All 800 explanations were judged blind by `gpt-oss-120b` (temperature 0) against
python-chess checks and Stockfish 18 evidence, on Faithfulness and Pedagogical Value (1–5).
Case 032 has no selected move and is excluded, and two pairs of cases share a FEN (001/039,
033/037), so the analysis unit is 17 positions. Averaged over the three narrators, the method
scored 3.80 against 2.05 (Faithfulness) and 3.73 against 1.70 (Pedagogical Value).

**E3, human review.** A human reviewer scored a blinded, shuffled sample from 0 to 1: one
explanation per position and system (68 items), plus 10 repeated ChessGPT items as a
consistency check. The three narrators scored 0.66 against 0.21 for ChessGPT, and the human
scores agreed with the judge (Spearman 0.72 and 0.71).

## Folder map

| Folder | Holds | Kind |
|---|---|---|
| `cases/` | `eval_cases.csv` (the 20 blocked-move cases), `thesis_results_appendix.csv` (the 50-position suite; the narrator input), `evaluation_scores_final_regenerated.csv` (an earlier single-generation run; the evidence builders take the case list from it), `eval_runner.py` (the prototype that produced the suite) | input; `eval_runner.py` is provenance |
| `cases/chessgpt_prompts/` | `prompt2.txt`–`prompt21.txt`, the ChessGPT prompt for each of the 20 cases; `Explanations.txt`, a first ChessGPT run that records the case-to-prompt order | input |
| `chessgpt_outputs/` | `Results10Repetitions.csv` (the 200 ChessGPT responses; the `.xlsx` is the provenance copy); `Human Evaluation of Explanations.xlsx` (the human reviewer's earlier 0–1 scores of those 200 responses, not used in the paper) | raw result |
| `evidence/` | `original/`: python-chess and Stockfish 18 evidence for the 20 cases with the raw UCI log (`build_evidence_original.py`; `build_evidence.py` is a later variant); `corrected/evidence.json`: the evidence in every judge packet, rebuilt from the UCI log by `corrected/prepare.py` | input |
| `narrator/` | `regenerate_final_explanations.py`, the source of the narrator prompt and facts. The generation scripts read it with `ast` and never run it | provenance |
| `generation_llama_chessgpt/` | Llama-3.3-70B generations (`generations/ours.jsonl`), the imported ChessGPT responses (`generations/chessgpt.jsonl`), their scripts and manifest, and `PROTOCOL.md` (the pre-registered analysis plan) | raw result |
| `generation_gemma_deepseek/` | Gemma-4-31B and DeepSeek-V4-Flash generations, scripts and manifest | raw result |
| `judge_rubric/` | `run_reviews.py` from the first 40-output audit; the judge rubric (`SYSTEM`) and the evidence encoding (`compact()`) are read from it | provenance |
| `judge_gptoss/` | the 800 blinded packets and sealed mapping (`packets/`), the 800 reviews (`reviews/gptoss120b_akashml_medium/`), the cost ledger, the frozen manifest, the scripts, and `reports/` (`summary.md`/`.json`, `integrity.json`) | raw result and report |
| `human_review/` | the blinded workbook as sent, the scored workbook as returned, the sealed mapping, the sample (`selection.json`), the scripts, and `reports/human_summary.md`/`.json` | input, raw result and report |
| `docs/` | `DECISIONS.md` (the study decisions) and `PROTOCOL.md` (the first audit, where the rubric came from) | provenance |
| `verify_data.py` | checks the shipped data files against the hashes in the frozen records | check |

## How each paper number is produced

E2 numbers come from `judge_gptoss/scripts/analyze.py`, which writes
`judge_gptoss/reports/summary.md` and `summary.json`. E3 numbers come from
`human_review/scripts/analyze_scores.py`, which writes `human_review/reports/human_summary.md`
and `.json`. Section names below are the headings of those `.md` files.

| Paper number | Value | Script → file, section |
|---|---|---|
| Table `tab:paper-xai`, per-narrator means and Δ | e.g. Llama 3.77 / +1.73, 3.66 / +1.95 | `analyze.py` → `summary.md`, "Each narrator vs ChessGPT" (columns Narrator(s), ChessGPT, Diff) |
| Table `tab:paper-xai`, "Three narrators" row, ChessGPT row | 3.80 / +1.75, 3.73 / +2.03; ChessGPT 2.05, 1.70 | `summary.md`, "Headline: pooled narrators vs ChessGPT" |
| Pooled 95% bootstrap intervals | [1.22, 2.24], [1.48, 2.51] | `summary.md`, "Headline", Diff [95% CI] |
| Pooled gains | +86%, +119% | `summary.md`, "Headline", % over ChessGPT |
| Higher on 14 of 17 positions | 14/1/2 (F), 14/0/3 (P) | `summary.md`, "Headline", +/0/− |
| Every narrator: Wilcoxon p < 0.001 | 7.6e-05 to 0.00027 | `summary.md`, "Each narrator vs ChessGPT", Wilcoxon p |
| Holm-adjusted p ≤ 0.002 | largest 0.002 | `summary.md`, "Each narrator vs ChessGPT", last column (Holm over the 12 tests of the three narrators); the per-block Holm values in parentheses are lower |
| Advantage holds without the 15 ChessGPT responses lacking an end-of-text marker | e.g. pooled +1.73, +2.03 | `summary.md`, "Sensitivity analyses", rows `exclude_chessgpt_without_eot`. The count 15 is `no_eot_marker_count` in `generation_llama_chessgpt/generations/chessgpt_import_report.json` and `chessgpt_without_eot` in `judge_gptoss/packets/build_report.json` |
| Geometric-fact positions (13): 4.39 vs 2.09, 4.31 vs 1.71; fallback positions (4): 1.88 vs 1.90, 1.85 vs 1.68 | | `summary.md`, "Geometric-fact vs fallback positions" |
| Every narrator higher at all 13 geometric-fact positions | 13/0/0 for each | `summary.json`, `geometric_vs_fallback.geometric.<metric>.<narrator>_higher_ties_lower` (the `.md` table shows the pooled count) |
| Friedman test over the three narrators | p = 0.00054 (F), 0.032 (P) | `summary.md`, "Narrator vs narrator", Friedman lines |
| Llama and DeepSeek do not differ significantly | Wilcoxon p 0.149 (F), 0.652 (P) | `summary.md`, "Narrator vs narrator", pair table |
| 800 explanations judged | 800 valid reviews | `summary.md`, first paragraph; `judge_gptoss/reports/integrity.json` |
| Human review: 68 explanations | 68 main items of 78 scored | `analyze_scores.py` → `human_summary.md`, first line |
| Human–judge agreement | Spearman 0.72 (F), 0.71 (P) | `human_summary.md`, "Agreement with the GPT-OSS judge", rows `main_68` |
| Narrators 0.66 vs ChessGPT 0.21, higher on 13 of 17, Wilcoxon p = 0.002 | p = 0.00165 | `human_summary.md`, "Means and comparison with ChessGPT", row "Three narrators" |
| Geometric-fact 0.82 vs 0.17; fallback 0.13 vs 0.33 | | `human_summary.md`, "Geometric-fact vs fallback positions" |
| The human review did not separate the narrators | Wilcoxon p 0.43–0.63 | `human_summary.md`, "Narrator pairs" |

The settings stated in the paper are recorded in the data: Stockfish 18, 1 thread, 64 MB hash,
200,000 nodes in `evidence/original/engine_evidence.json` (`engine`); narrator temperature 0.4
and reasoning off in the `body_template` of each `generations/*_run_config.json`; ChessGPT
sampling settings in `generation_llama_chessgpt/manifest.json` (`chessgpt`); the judge model,
host and settings in `judge_gptoss/manifest.json` (`judge`).

## Reproduce

Run from the repository root after `uv sync`. None of these commands uses the network.

| Command | What it does | Writes |
|---|---|---|
| `cd experiments/explanation_eval/judge_gptoss/scripts && uv run python analyze.py` | all E2 statistics from the 800 reviews | rewrites `judge_gptoss/reports/summary.md` and `summary.json` (identical apart from `generated_utc`) |
| `cd experiments/explanation_eval/human_review && uv run python scripts/analyze_scores.py` | all E3 statistics from the scored workbook; checks that the returned rows match the sheet that was sent | rewrites `human_review/reports/human_summary.md` and `.json` (identical) |
| `uv run python experiments/explanation_eval/verify_data.py` | checks the shipped data files against the hashes recorded in the frozen manifests and reports; exit status 1 on any mismatch (`--verbose` lists every entry) | nothing |
| `cd experiments/explanation_eval/judge_gptoss/scripts && uv run python integrity.py` | read-only checks of the 800 reviews: packets and judge config equal the manifest, one valid review per packet, each request equals the frozen request template, served provider and model, billed cost, ledger, and `summary.json` recomputed from the raw reviews | rewrites `judge_gptoss/reports/integrity.json` (identical apart from `generated_utc`) |
| `cd experiments/explanation_eval/generation_llama_chessgpt/scripts && uv run python generate_ours.py --check` | rebuilds the 20 narrator prompts from `narrator/regenerate_final_explanations.py` and checks them against the frozen extract; prints a dry-run request body | nothing (the frozen outputs are write-once and identical) |
| `cd experiments/explanation_eval/generation_gemma_deepseek/scripts && uv run python generate_narrators.py --check` | the same prompt rebuild, asserting that all 20 (system, user) pairs are byte-identical to the Llama run's prompts and to all 200 Llama records | nothing (as above) |

The commands that rewrite a report leave it unchanged apart from the timestamp. Three further
offline rebuilds also reproduce shipped files exactly and write nothing:
`judge_gptoss/scripts/full_judge.py build` (the 800 packets and the sealed mapping),
`generation_llama_chessgpt/scripts/import_chessgpt.py` (the cleaned ChessGPT texts) and
`evidence/corrected/prepare.py` (the corrected evidence).

## What cannot be re-run

- **The paid runs.** The generation and judging drivers (`generate_ours.py --run`,
  `generate_narrators.py --run`, `full_judge.py pilot|run`) called OpenRouter with a personal
  key and a spending cap. They are kept as the record of how the data was produced. Re-running
  them would also not reproduce the texts or scores exactly, because the narrators sample at
  temperature 0.4 and the hosts may change.
- **The ChessGPT responses.** They were generated outside this repository by the human
  reviewer; only the outputs and the stated sampling settings are kept (seed and hardware were
  not recorded).
- **The case suite.** `cases/thesis_results_appendix.csv` came from `cases/eval_runner.py`, an
  earlier prototype with three b-threads (not the paper's engine). Its event selection
  (bppy's default strategy) picks at random among the requested moves that are not blocked, so
  the selected moves, and with them the suite, cannot be regenerated.
  `eval_runner.py` also calls an LLM API. It is kept as the record of where the 50 positions
  came from.
- **The frozen records.** The manifests (`*/manifest.json`, `evidence/corrected/manifest.json`)
  and several reports were written before the files were moved here, so their paths use the
  old folder layout and the old surrounding project. They are historical records and are not
  rewritten. `verify_data.py` maps the old paths to the current layout. Script hashes in them
  are not checked, because the scripts were edited afterwards for paths and dead code.

## Data notes

- **68 vs 78 human-scored items.** The human reviewer scored 78 items. 68 are the main sample
  (17 positions × 4 systems) reported in the paper. The other 10 are ChessGPT responses the
  reviewer had already scored in `chessgpt_outputs/Human Evaluation of Explanations.xlsx`,
  repeated without notice as a consistency check (`human_summary.md`, "Test-retest on 10
  repeated ChessGPT items"). The reviewer did not return a definition of the 0–1 scale.
- **Case 031.** The human reviewer flagged case 031 as an impossible position: White has all
  8 pawns and two light-squared bishops. It is kept in every analysis.
- **ChessGPT end-of-text marker.** 15 of the 200 ChessGPT responses have no
  `<|endoftext|>` marker. They are kept in the primary analysis and excluded in a sensitivity
  analysis. The import report records their word counts (15 to 102); no script checks token
  counts against the 128-token limit.
- **Excluded case.** Case 032 (no selected move) was generated and judged but is excluded from
  every analysis.
- **Earlier runs not included.** An earlier judge study with a different model, screening runs
  with other narrators and judges, and the first audit's reviews are not part of this
  repository. `docs/DECISIONS.md` records why they were replaced.
