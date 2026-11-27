# Full GPT-OSS-120B judging: summary

Judge `openai/gpt-oss-120b`, host **AkashML** (`akashml/bf16`, bf16), temperature 0, reasoning effort medium, max_tokens 16384. 800 valid reviews {'valid': 800}. Analysis unit: 17 positions (reps averaged within case × system; duplicate FENs 001/039 and 033/037 merged; 032 excluded). There is no main narrator: the headline result pools the three narrators.

## Headline: pooled narrators vs ChessGPT

For each position, the mean over the three narrators (all reps) is compared with ChessGPT. The Holm adjustment is within this block (4 tests).

| Metric | n | Narrator(s) | ChessGPT | Diff [95% CI] | % over ChessGPT | Median | +/0/− | Sign p (Holm) | Wilcoxon p (Holm) |
|---|---|---|---|---|---|---|---|---|---|
| faithfulness | 17 | 3.80 | 2.05 | +1.75 [+1.22, +2.24] | +86% | +2.00 | 14/1/2 | 0.004 (0.008) | 0.00015 (0.00061) |
| pedagogical_value | 17 | 3.73 | 1.70 | +2.03 [+1.48, +2.51] | +119% | +2.48 | 14/0/3 | 0.013 (0.013) | 0.00021 (0.00064) |

## Each narrator vs ChessGPT (17 positions)

Holm in parentheses: within each narrator's block (4 tests). The last column is Holm across the 12 tests of the three narrators.

### Llama 3.3 70B

| Metric | n | Narrator(s) | ChessGPT | Diff [95% CI] | % over ChessGPT | Median | +/0/− | Sign p (Holm) | Wilcoxon p (Holm) | Holm, 12-test family (sign / Wilcoxon) |
|---|---|---|---|---|---|---|---|---|---|---|
| faithfulness | 17 | 3.77 | 2.05 | +1.73 [+1.12, +2.27] | +84% | +2.30 | 14/0/3 | 0.013 (0.025) | 0.00027 (0.00085) | 0.025 / 0.002 |
| pedagogical_value | 17 | 3.66 | 1.70 | +1.95 [+1.36, +2.48] | +115% | +2.50 | 14/0/3 | 0.013 (0.025) | 0.00021 (0.00085) | 0.025 / 0.002 |

### Gemma 4 31B

| Metric | n | Narrator(s) | ChessGPT | Diff [95% CI] | % over ChessGPT | Median | +/0/− | Sign p (Holm) | Wilcoxon p (Holm) | Holm, 12-test family (sign / Wilcoxon) |
|---|---|---|---|---|---|---|---|---|---|---|
| faithfulness | 17 | 4.11 | 2.05 | +2.06 [+1.50, +2.55] | +101% | +2.50 | 15/0/2 | 0.002 (0.005) | 0.00015 (0.00061) | 0.012 / 0.002 |
| pedagogical_value | 17 | 3.96 | 1.70 | +2.25 [+1.63, +2.79] | +132% | +2.90 | 14/1/2 | 0.004 (0.005) | 0.00015 (0.00061) | 0.013 / 0.002 |

### DeepSeek V4 Flash

| Metric | n | Narrator(s) | ChessGPT | Diff [95% CI] | % over ChessGPT | Median | +/0/− | Sign p (Holm) | Wilcoxon p (Holm) | Holm, 12-test family (sign / Wilcoxon) |
|---|---|---|---|---|---|---|---|---|---|---|
| faithfulness | 17 | 3.52 | 2.05 | +1.47 [+0.97, +1.96] | +72% | +1.45 | 15/0/2 | 0.002 (0.002) | 0.00014 (0.00041) | 0.012 / 0.002 |
| pedagogical_value | 17 | 3.59 | 1.70 | +1.89 [+1.41, +2.34] | +111% | +2.20 | 16/0/1 | 0.00027 (0.00055) | 7.6e-05 (0.00031) | 0.002 / 0.00092 |

## Sensitivity analyses (mean difference vs ChessGPT [95% CI], Wilcoxon p)

| Comparison | Analysis | F diff [CI] | F Wilcoxon p | P diff [CI] | P Wilcoxon p |
|---|---|---|---|---|---|
| Pooled narrators (method) | primary | +1.75 [+1.22, +2.24] (n=17) | 0.00015 | +2.03 [+1.48, +2.51] (n=17) | 0.00021 |
| Pooled narrators (method) | exclude_chessgpt_without_eot | +1.73 [+1.20, +2.21] (n=17) | 0.00015 | +2.03 [+1.49, +2.51] (n=17) | 0.00015 |
| Pooled narrators (method) | case_level_19 | +1.77 [+1.28, +2.20] (n=19) | 3.8e-05 | +2.08 [+1.58, +2.51] (n=19) | 5.3e-05 |
| Pooled narrators (method) | rep1_only | +1.99 [+1.23, +2.68] (n=17) | 0.00043 | +2.22 [+1.46, +2.88] (n=17) | 0.00012 |
| Pooled narrators (method) | exclude_degenerate_run | +1.75 [+1.22, +2.24] (n=17) | 0.00015 | +2.03 [+1.48, +2.52] (n=17) | 0.00021 |
| Llama 3.3 70B | primary | +1.73 [+1.12, +2.27] (n=17) | 0.00027 | +1.95 [+1.36, +2.48] (n=17) | 0.00021 |
| Llama 3.3 70B | exclude_chessgpt_without_eot | +1.70 [+1.10, +2.24] (n=17) | 0.00029 | +1.95 [+1.36, +2.47] (n=17) | 0.00021 |
| Llama 3.3 70B | case_level_19 | +1.75 [+1.20, +2.24] (n=19) | 7.2e-05 | +2.00 [+1.47, +2.46] (n=19) | 5e-05 |
| Llama 3.3 70B | rep1_only | +1.91 [+1.12, +2.68] (n=17) | 0.001 | +2.09 [+1.32, +2.79] (n=17) | 0.00034 |
| Llama 3.3 70B | exclude_degenerate_run | +1.73 [+1.12, +2.28] (n=17) | 0.00029 | +1.95 [+1.36, +2.48] (n=17) | 0.00021 |
| Gemma 4 31B | primary | +2.06 [+1.50, +2.55] (n=17) | 0.00015 | +2.25 [+1.63, +2.79] (n=17) | 0.00015 |
| Gemma 4 31B | exclude_chessgpt_without_eot | +2.03 [+1.48, +2.52] (n=17) | 0.00015 | +2.25 [+1.64, +2.78] (n=17) | 0.00015 |
| Gemma 4 31B | case_level_19 | +2.11 [+1.59, +2.55] (n=19) | 3.8e-05 | +2.33 [+1.77, +2.81] (n=19) | 3.8e-05 |
| Gemma 4 31B | rep1_only | +2.24 [+1.35, +3.03] (n=17) | 0.00037 | +2.41 [+1.53, +3.18] (n=17) | 0.00031 |
| Gemma 4 31B | exclude_degenerate_run | +2.06 [+1.50, +2.55] (n=17) | 0.00015 | +2.25 [+1.63, +2.79] (n=17) | 0.00015 |
| DeepSeek V4 Flash | primary | +1.47 [+0.97, +1.96] (n=17) | 0.00014 | +1.89 [+1.41, +2.34] (n=17) | 7.6e-05 |
| DeepSeek V4 Flash | exclude_chessgpt_without_eot | +1.45 [+0.95, +1.92] (n=17) | 0.00015 | +1.88 [+1.41, +2.32] (n=17) | 7.6e-05 |
| DeepSeek V4 Flash | case_level_19 | +1.45 [+0.99, +1.89] (n=19) | 5.3e-05 | +1.89 [+1.45, +2.30] (n=19) | 1.9e-05 |
| DeepSeek V4 Flash | rep1_only | +1.82 [+1.12, +2.53] (n=17) | 0.00067 | +2.15 [+1.47, +2.79] (n=17) | 0.00018 |
| DeepSeek V4 Flash | exclude_degenerate_run | +1.47 [+0.97, +1.96] (n=17) | 0.00014 | +1.89 [+1.41, +2.34] (n=17) | 7.6e-05 |

## Narrator vs narrator (17 positions)

| Pair (a − b) | Metric | a | b | Diff [95% CI] | a higher/tie/b higher | Sign p (Holm 12) | Wilcoxon p (Holm 12) |
|---|---|---|---|---|---|---|---|
| Llama 3.3 70B − Gemma 4 31B | faithfulness | 3.77 | 4.11 | -0.33 [-0.49, -0.17] | 2/0/15 | 0.002 (0.021) | 0.002 (0.021) |
| Llama 3.3 70B − Gemma 4 31B | pedagogical_value | 3.66 | 3.96 | -0.30 [-0.45, -0.15] | 3/2/12 | 0.035 (0.211) | 0.005 (0.038) |
| Llama 3.3 70B − DeepSeek V4 Flash | faithfulness | 3.77 | 3.52 | +0.25 [-0.04, +0.56] | 11/0/6 | 0.332 (0.997) | 0.149 (0.595) |
| Llama 3.3 70B − DeepSeek V4 Flash | pedagogical_value | 3.66 | 3.59 | +0.06 [-0.20, +0.32] | 9/0/8 | 1.000 (1.000) | 0.652 (1.000) |
| Gemma 4 31B − DeepSeek V4 Flash | faithfulness | 4.11 | 3.52 | +0.59 [+0.31, +0.89] | 13/3/1 | 0.002 (0.020) | 0.00085 (0.010) |
| Gemma 4 31B − DeepSeek V4 Flash | pedagogical_value | 3.96 | 3.59 | +0.36 [+0.10, +0.64] | 11/3/3 | 0.057 (0.287) | 0.020 (0.142) |

Friedman test across the three narrators (17 blocks; mean ranks in the order Llama, Gemma, DeepSeek; higher rank = higher score):

- faithfulness: χ² = 15.05 (tie-corrected), asymptotic p = 0.00054, permutation p = 0.0005; mean ranks Llama 3.3 70B 1.76, Gemma 4 31B 2.74, DeepSeek V4 Flash 1.50
- pedagogical_value: χ² = 6.89 (tie-corrected), asymptotic p = 0.032, permutation p = 0.033; mean ranks Llama 3.3 70B 1.76, Gemma 4 31B 2.50, DeepSeek V4 Flash 1.74

## Geometric-fact vs fallback positions

Fallback cases are 009, 027, 038 and 047 (4 positions); the other 13 positions are geometric-fact.

| Group | Metric | n | Llama | Gemma | DeepSeek | Pooled | ChessGPT | Pooled − ChessGPT (+/0/−) | Llama / Gemma / DeepSeek − ChessGPT |
|---|---|---|---|---|---|---|---|---|---|
| geometric | faithfulness | 13 | 4.43 | 4.72 | 4.01 | 4.39 | 2.09 | +2.30 (13/0/0) | +2.34 / +2.63 / +1.92 |
| geometric | pedagogical_value | 13 | 4.29 | 4.61 | 4.04 | 4.31 | 1.71 | +2.60 (13/0/0) | +2.58 / +2.90 / +2.33 |
| fallback | faithfulness | 4 | 1.62 | 2.10 | 1.92 | 1.88 | 1.90 | -0.02 (1/1/2) | -0.27 / +0.20 / +0.02 |
| fallback | pedagogical_value | 4 | 1.60 | 1.82 | 2.12 | 1.85 | 1.68 | +0.17 (1/0/3) | -0.08 / +0.15 / +0.45 |

## Consistency (mean within-position SD across the 10 reps)

| Metric | Llama 3.3 70B | Gemma 4 31B | DeepSeek V4 Flash | ChessGPT |
|---|---|---|---|---|
| faithfulness | 0.71 | 0.61 | 1.05 | 1.09 |
| pedagogical_value | 0.63 | 0.60 | 0.90 | 0.67 |

## Agreement with the human reviewer's earlier ChessGPT scores (200 responses)

The human mean is 0.042 (0–1 scale, mostly 0). Spearman ρ with a permutation p (10,000). Ties limit ρ.

| Metric | Level | n | ρ | perm p |
|---|---|---|---|---|
| faithfulness | response_level | 200 | 0.071 | 0.325 |
| pedagogical_value | response_level | 200 | 0.154 | 0.029 |
| faithfulness | position_level | 17 | 0.006 | 0.983 |
| pedagogical_value | position_level | 17 | 0.268 | 0.290 |

## Descriptives, validity, quotes, cost

| System | n | mean F / P (all 20 cases) | claims | exact quotes | contradicted claims | reviews with ≥1 contradicted | re-requested | mean tokens in / out | cost |
|---|---|---|---|---|---|---|---|---|---|
| Llama 3.3 70B | 200 | 3.81 / 3.67 | 658 | 645 (98%) | 104 | 49 | 7 | 3290 / 1612 | $0.0776 |
| Gemma 4 31B | 200 | 4.16 / 3.97 | 602 | 598 (99%) | 86 | 43 | 0 | 3263 / 1425 | $0.0680 |
| DeepSeek V4 Flash | 200 | 3.52 / 3.56 | 523 | 507 (97%) | 121 | 89 | 7 | 3266 / 1631 | $0.0782 |
| ChessGPT | 200 | 2.07 / 1.70 | 582 | 559 (96%) | 314 | 163 | 4 | 3258 / 1589 | $0.0752 |

Ledger total (pilot + full run, all attempts): $0.301935. Served: {'AkashML / openai/gpt-oss-120b': 800}.

Caveats: a single automated judge; the 17 positions are a curated set, so these are not population estimates and not human learning outcomes. Blinding is partial (the systems write in different styles).
