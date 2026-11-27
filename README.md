# Explainable Chess through Scenario-Based Programming and Semantic Trace Grounding

This repository holds the code and data behind the paper "Explainable Chess through
Scenario-Based Programming and Semantic Trace Grounding". It contains the chess player
(a Scenario-Based Programming engine built on `bppy`, with a C++ alpha-beta search
extension), the game loop used to calibrate its playing strength against Stockfish (E1),
and the data and analysis scripts for the explanation-quality evaluation (E2) and the
blind human review (E3).

## Repository layout

- `sbp_engine/`: the SBP Logic Module (B-threads, arbitration strategy, Engine-Memory,
  opening book), the Semantic Trace and the Groq-based live commentary.
- `cpp_search/`: C++ Tactical Search Module (alpha-beta search and evaluation on top of
  the THC move generator), built as the `cpp_search` pybind11 extension by `setup.py`.
- `scripts/`: `play_1_game.py`, the game loop against Stockfish used for E1.
- `tests/`: pytest suite for the engine.
- `experiments/calibration/`: E1 game logs (one file per Stockfish Elo bracket) and
  `parse_logs.py`, which computes the calibration table and the pooled Elo estimate.
- `experiments/explanation_eval/`: E2 and E3 data and scripts (cases, generated
  explanations, judge reviews, human review); see
  [`experiments/explanation_eval/README.md`](experiments/explanation_eval/README.md).

## Requirements

- Python 3.14, managed with [uv](https://docs.astral.sh/uv/) (the version is pinned in
  `.python-version`).
- A C++ compiler (C++11) to build the pybind11 extension in `cpp_search/`.
- Stockfish, either on `PATH` or given by the `STOCKFISH_PATH` environment variable.
  Needed by `scripts/play_1_game.py` and by the E2 evidence scripts, not by the tests
  or the analysis scripts.
- `GROQ_API_KEY` (environment or `.env`), only for live commentary mode.
- An OpenRouter key, only for re-running the paid explanation generation and judging.
  It is not needed to reproduce the reported numbers from the shipped data.

## Install

```sh
uv sync
```

This creates `.venv/`, installs the dependencies and builds the C++ extension in place
(`cpp_search*.so` at the repository root). If the `.so` file is deleted without a change
to the C++ sources, uv reuses its cached build; rebuild it with:

```sh
uv sync --reinstall-package sbp-chess-engine
```

## Tests

```sh
uv run pytest
```

## Reproducing the paper's results

All commands are run from the repository root unless a `cd` is shown.

### E1: playing strength (calibration table and pooled Elo)

From the shipped game logs (80 games, ten per bracket from 1400 to 2100):

```sh
uv run python experiments/calibration/parse_logs.py
```

This prints the per-bracket wins, draws, losses, points and score of the calibration
table, followed by the pooled Elo estimate (maximum-likelihood fit of a single rating
over all 80 games, draws counted as half a point) with its standard error.

### E1: re-playing the calibration games

`scripts/play_1_game.py` plays the engine against Stockfish and appends a Markdown log
(moves, B-thread reasoning, timing and the PGN) to a file in the current directory.
The paper's setting is Stockfish with `UCI_LimitStrength` at the bracket Elo, one second
per Stockfish move, colours alternating, and the engine at depth 5 in the middlegame and
8 in the endgame (the defaults). One bracket:

```sh
uv run python scripts/play_1_game.py --elo 1600 --games 10
```

This writes `game_logs_1600.md`. Repeat for 1400 to 2100 and run `parse_logs.py` on the
folder holding the new logs:

```sh
uv run python experiments/calibration/parse_logs.py path/to/new/logs
```

A game took between about 1.5 and 2.5 minutes in our tests (depending on its length),
so one bracket takes roughly 15 to 25 minutes and all eight about two to three hours. Opening lines are chosen at random from the book
(`--seed N` makes the choice repeatable), and Stockfish under a time limit is not
deterministic, so re-played games will differ from the shipped ones. Other options
(`--depth N` for a fixed-depth Stockfish, `--endgame-depth`, `--log`) are listed by
`uv run python scripts/play_1_game.py --help`.

### E2: explanation quality (judge scores)

```sh
cd experiments/explanation_eval/judge_gptoss/scripts && uv run python analyze.py
```

### E3: blind human review

```sh
cd experiments/explanation_eval/human_review && uv run python scripts/analyze_scores.py
```

Both scripts read the shipped data, make no network calls and rewrite their report files
under `reports/`. To check the shipped data against its recorded hashes:

```sh
uv run python experiments/explanation_eval/verify_data.py
```

See [`experiments/explanation_eval/README.md`](experiments/explanation_eval/README.md)
for the data files, the report contents and how each number in the paper is derived.

### Playing a game with live commentary

```sh
uv run python scripts/play_1_game.py --elo 1600 --commentary
```

With `--commentary`, each engine move and its Semantic Trace are sent to an LLM via the
Groq API in a background thread, and the commentary is inserted into the game log. This
needs `GROQ_API_KEY` and makes paid API calls; it is off by default.

## Notes on the code vs. the paper

- The paper counts 35 B-threads (6 tactical, 17 strategic, 5 guardrails, 5 endgame,
  2 mixed and fallback); `sbp_engine/api.py` registers 33.
- The 20 explanation cases of E2 were produced by an earlier prototype of the engine
  (`experiments/explanation_eval/cases/eval_runner.py`), not by `sbp_engine`.
- E1 was run with the endgame search depth at 8 ply, the paper's second configuration
  (the engine's default is 7). The shipped logs record this in each game's `Config:` line.
- Semantic Trace (`get_engine_move(...)[1]["trace"]`):
  - Moves selected through `fallback_safe_move` get confidence 0.35, the lowest band of
    the normal selection path, rather than 0.1 or below; 0.1 is given only by the
    Graduated Guardrail path.
  - `requested_by` is the first word of the selected move's scenario label. For some
    threads the label names another thread (for example `blockade_passed_pawns` labels
    its moves `improve_pawn_structure`, `evict_opponent_outpost` uses `create_threats`,
    and `pin_and_skewer_detection` uses `create_pin_skewer`).
- In the shipped E1 logs, Stockfish is labelled "Stockfish (Depth 10)" although it played
  Elo-limited at one second per move; the `Config:` line of each game records
  `SF LimitStrength=True` and the bracket Elo. Logs written by the current script label it
  "Stockfish (Elo N)".

## Licences

- This repository: Copyright (c) 2026 the authors of the paper. All rights
  reserved. No licence is granted. The code and data are provided for review
  of the paper only and may not be reused, modified or redistributed without
  written permission from the authors.
- THC chess library (`cpp_search/thc.cpp`, `cpp_search/thc.h`): MIT, see
  `cpp_search/THC_LICENSE`. The statement above does not apply to these files.
- Dependencies installed by `uv sync` are not part of this repository and keep
  their own licences (for example `chess` is GPL-3.0-or-later and `bppy` is MIT).
