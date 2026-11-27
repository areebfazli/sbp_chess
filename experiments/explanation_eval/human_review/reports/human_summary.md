# Human evaluation: summary

78 items scored (68 main = 17 positions x 4 systems; 10 repeated ChessGPT items). Scale 0-1. Scale definition returned: no.

## Means and comparison with ChessGPT (17 positions, paired)

| System | Human mean | vs ChessGPT diff [95% CI] | +/0/- | sign p | Wilcoxon p |
|---|---|---|---|---|---|
| Llama-3.3-70B | 0.66 | +0.45 [+0.21, +0.68] | 13/1/3 | 0.0213 | 0.00262 |
| Gemma-4-31B | 0.68 | +0.47 [+0.24, +0.69] | 12/2/3 | 0.0352 | 0.00269 |
| DeepSeek-V4-Flash | 0.65 | +0.44 [+0.23, +0.65] | 12/3/2 | 0.0129 | 0.00244 |
| Three narrators | 0.66 | +0.46 [+0.23, +0.67] | 13/1/3 | 0.0213 | 0.00165 |
| ChessGPT | 0.21 | - | - | - | - |

## Narrator pairs

| Pair | diff | +/0/- | Wilcoxon p |
|---|---|---|---|
| Llama-3.3-70B - Gemma-4-31B | -0.02 | 4/8/5 | 0.43 |
| Llama-3.3-70B - DeepSeek-V4-Flash | +0.01 | 7/5/5 | 0.629 |
| Gemma-4-31B - DeepSeek-V4-Flash | +0.03 | 7/4/6 | 0.499 |

## Geometric-fact vs fallback positions

| Group | n | Llama | Gemma | DeepSeek | Pooled | ChessGPT | pooled-ChessGPT (+/0/-) |
|---|---|---|---|---|---|---|---|
| geometric | 13 | 0.82 | 0.86 | 0.79 | 0.82 | 0.17 | +0.66 (12/0/1) |
| fallback | 4 | 0.12 | 0.08 | 0.20 | 0.13 | 0.33 | -0.19 (1/1/2) |

## Agreement with the GPT-OSS judge (same explanations)

| Items | Metric | Spearman | perm p |
|---|---|---|---|
| main_68 | faithfulness | 0.72 | 0.0001 |
| main_68 | pedagogical_value | 0.71 | 0.0001 |
| all_78 | faithfulness | 0.65 | 0.0001 |
| all_78 | pedagogical_value | 0.68 | 0.0001 |

## Test-retest on 10 repeated ChessGPT items

Earlier mean 0.30, now 0.27; exact agreement 60%; within 0.2: 80%; mean |diff| 0.13; Spearman 0.73.
All ChessGPT items were also in the earlier 200-item scoring. chessgpt_main_17: earlier mean 0.05, now 0.21; exact 59%; now higher/equal/lower 7/10/0.
All ChessGPT items were also in the earlier 200-item scoring. chessgpt_all_27: earlier mean 0.14, now 0.23; exact 59%; now higher/equal/lower 8/16/3.
