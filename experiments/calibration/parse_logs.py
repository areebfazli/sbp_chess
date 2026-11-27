"""Summarise the E1 calibration logs: per-bracket W/D/L table and pooled Elo fit.

Usage: python parse_logs.py [LOG_DIR]
LOG_DIR defaults to the game_logs/ folder next to this script and must contain
game_logs_<ELO>.md files as written by scripts/play_1_game.py in Elo mode.
"""
import os
import glob
import math
import re
import sys


def parse_log(path):
    """Return (wins, draws, losses) for SBP in one log file.

    Each game's colour and result are read from its PGN headers
    ([White "..."] and [Result "..."]); SBP's player name contains "SBP".
    """
    wins = draws = losses = 0
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Split by "Game N Started!" to get each game's chunk
    for game in content.split("Started!")[1:]:
        white_match = re.search(r'^\[White "([^"]*)"\]', game, re.MULTILINE)
        result_match = re.search(r'^\[Result "(1-0|0-1|1/2-1/2)"\]', game, re.MULTILINE)
        if not (white_match and result_match):
            continue  # unfinished game without a PGN
        sbp_is_white = "SBP" in white_match.group(1)
        result_str = result_match.group(1)

        if result_str == '1-0':
            if sbp_is_white: wins += 1
            else: losses += 1
        elif result_str == '0-1':
            if sbp_is_white: losses += 1
            else: wins += 1
        else:
            draws += 1
    return wins, draws, losses


def parse_dir(log_dir):
    """Return {opponent_elo: (wins, draws, losses)} for all game_logs_<ELO>.md in log_dir."""
    results = {}
    for log_file in sorted(glob.glob(os.path.join(log_dir, "game_logs_*.md"))):
        elo_match = re.search(r'game_logs_(\d+)\.md$', log_file)
        if not elo_match:
            continue
        results[int(elo_match.group(1))] = parse_log(log_file)
    return results


def expected_score(rating, opponent):
    """Standard logistic Elo expectation."""
    return 1.0 / (1.0 + 10.0 ** ((opponent - rating) / 400.0))


def pooled_elo(results):
    """Maximum-likelihood rating R over all games, with its standard error.

    Each game contributes score s (1, 0.5 for a draw, 0) against the bracket
    Elo; the MLE solves sum(s - E(R)) = 0. E is increasing in R, so bisection
    finds the unique root (it exists when the total score is strictly between
    0 and the number of games).

    Standard error: 1/sqrt(I(R)), where I(R) = (ln10/400)^2 * sum E(1-E) is the
    Fisher information of the logistic (binomial) model at the MLE. Draws are
    treated as half-points in that model, so this is an approximate,
    large-sample interval over all games pooled.
    """
    games = []  # (opponent_elo, score)
    for elo, (w, d, l) in results.items():
        games += [(elo, 1.0)] * w + [(elo, 0.5)] * d + [(elo, 0.0)] * l
    total = sum(s for _, s in games)
    if not games or total <= 0 or total >= len(games):
        return None

    def score_eq(r):
        return total - sum(expected_score(r, opp) for opp, _ in games)

    lo, hi = -2000.0, 6000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if score_eq(mid) > 0:
            lo = mid
        else:
            hi = mid
    rating = (lo + hi) / 2

    k = math.log(10) / 400.0
    info = k * k * sum(expected_score(rating, opp) * (1 - expected_score(rating, opp)) for opp, _ in games)
    return rating, 1.0 / math.sqrt(info), len(games)


def main():
    log_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "game_logs")
    results = parse_dir(log_dir)

    print("Elo\tWins\tDraws\tLosses\tPoints\tWinRate")
    for elo in sorted(results.keys()):
        w, d, l = results[elo]
        points = w + 0.5 * d
        total = w + d + l
        winrate = points / total * 100 if total > 0 else 0
        print(f"{elo}\t{w}\t{d}\t{l}\t{points}\t{winrate:.1f}%")

    fit = pooled_elo(results)
    if fit is not None:
        rating, se, n = fit
        print()
        print(f"Pooled Elo (maximum-likelihood fit over {n} games): {rating:.1f}")
        print(f"Standard error (Fisher information): {se:.1f}; "
              f"approx. 95% interval: {rating - 1.96 * se:.0f} to {rating + 1.96 * se:.0f}")


if __name__ == "__main__":
    main()
