# Blinded human review (E3)

A human reviewer scored a blinded sample of the explanations from 0 to 1. The paper reports the
68 main items; this folder holds the sheet as sent, the sheet as returned, the sealed key and
the analysis.

## Files

```
Human_Evaluation_Blinded_Explanations.xlsx         the workbook sent to the human reviewer
Human_Evaluation_Blinded_Explanations_scored.xlsx  the same workbook as returned, with scores and comments
mapping_sealed.json                                the key: item ID -> system, case, rep (not sent)
selection.json                                     seed, sample rule and sha256 of the sources
scripts/build_sheet.py                             builds the workbook, the mapping and selection.json
scripts/analyze_scores.py                          -> reports/human_summary.md and .json
```

## What is in the workbook

The "Scoring" sheet has 78 anonymous explanations (IDs H01–H78) in random order. Each row gives
the starting FEN, a lichess board link, the side to move, the considered (rejected) move, the
selected move, the engine rule and the explanation, with an empty score column (0–1) and a
comment column. The "Instructions" sheet asks the human reviewer to use the same 0–1 scale as
the earlier scoring of the 200 ChessGPT responses, and to define what 0, 1 and intermediate
scores mean. No definition was returned.

Sample (seed 2026092801, see `selection.json`):
- **Main set, 68 items:** 17 positions × 4 systems (Llama-3.3-70B, Gemma-4-31B,
  DeepSeek-V4-Flash, ChessGPT), one explanation per (position, system) with a randomly drawn
  rep. For the merged positions, 001/039 and 033/037, one of the two cases was drawn. Case 032
  is excluded.
- **Consistency check, 10 items:** ChessGPT responses the human reviewer had already scored in
  `../chessgpt_outputs/Human Evaluation of Explanations.xlsx` (four with non-zero and six with
  zero earlier scores, none of them in the main set). The earlier scores are stored in the
  sealed mapping. The workbook does not say that any items are repeats.

ChessGPT texts are the cleaned versions used for judging, with `<|endoftext|>` removed. Blinding
is partial, because the systems write in different styles.

## Analysis

`scripts/analyze_scores.py` joins the returned scores to `mapping_sealed.json` by item ID,
checks that the returned rows match the sheet that was sent, and reports:
- human means per system on the 17 positions, and each narrator and the pooled narrators vs
  ChessGPT (paired by position; sign and Wilcoxon tests, bootstrap CI);
- the narrator pairs;
- geometric-fact vs fallback positions;
- Spearman agreement between the human scores and the gpt-oss-120b judge on the same
  explanations (`../judge_gptoss/reviews/`, same case and rep), on the 68 main items and on
  all 78;
- test–retest agreement on the 10 repeated items.

The human reviewer's comments are copied into `reports/human_summary.json`. In three of them
(items of case 031) the reviewer notes that case 031 is an impossible position: White has all
8 pawns and two light-squared bishops.

## Reproduce

From the repository root, after `uv sync` (no network):

```
cd experiments/explanation_eval/human_review && uv run python scripts/analyze_scores.py
```

It rewrites `reports/human_summary.md` and `.json` with identical content. `../README.md` maps
each paper number to its section of `reports/human_summary.md`. `scripts/build_sheet.py` draws
the sample deterministically, but it overwrites the workbook, the key and `selection.json`, so
do not run it in place; it is kept as the record of how the sample was drawn.
