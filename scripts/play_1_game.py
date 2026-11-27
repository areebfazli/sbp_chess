"""Play the SBP engine against Stockfish and append Markdown game logs.

This is the game loop used for the paper's E1 calibration. Each game appends
its move-by-move log and PGN to a Markdown file in the current directory,
in the format read by experiments/calibration/parse_logs.py.

Examples:
  # One ten-game calibration bracket (as in the paper):
  python scripts/play_1_game.py --elo 1600 --games 10
  # Fixed-depth opponent:
  python scripts/play_1_game.py --depth 10
  # Live LLM commentary (needs GROQ_API_KEY):
  python scripts/play_1_game.py --elo 1600 --commentary
"""
import argparse
import datetime
import os
import random
import sys
import time

import chess
import chess.engine
import chess.pgn
from sbp_engine.core import DualBoard, EngineMemory, EngineConfig
from sbp_engine.api import get_engine_move
from sbp_engine.stockfish import stockfish_path

STOCKFISH_PATH = stockfish_path()

# -------------------------------------------------------------
# ENGINE CONFIGURATION
# -------------------------------------------------------------
V5_DEPTH = 5
STOCKFISH_MOVE_TIME = 1.0  # seconds per Stockfish move in Elo mode (as in the paper)


def play_one_game(game_number, v5_is_white, args):
    EngineConfig.SEARCH_DEPTH = V5_DEPTH
    EngineConfig.ENDGAME_SEARCH_DEPTH = args.endgame_depth

    limit_strength = args.elo is not None

    board = DualBoard()
    memory = EngineMemory()

    commentator = None
    if args.commentary:
        from sbp_engine.llm_commentary import LLMCommentator
        commentator = LLMCommentator(enabled=True)

    engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
    try:
        # Opponent: Stockfish limited to an Elo rating, or searching to a fixed depth.
        if limit_strength:
            engine.configure({"UCI_LimitStrength": True, "UCI_Elo": args.elo})
            sf_name = f"Stockfish (Elo {args.elo})"
            sf_limit = chess.engine.Limit(time=STOCKFISH_MOVE_TIME)
        else:
            engine.configure({"UCI_LimitStrength": False})
            sf_name = f"Stockfish (Depth {args.depth})"
            sf_limit = chess.engine.Limit(depth=args.depth)

        log_content = []
        def log_print(text):
            print(text)
            log_content.append(text)

        white_name = "SBP V5" if v5_is_white else sf_name
        black_name = sf_name if v5_is_white else "SBP V5"
        sf_depth = args.depth if not limit_strength else "n/a"
        sf_elo = args.elo if limit_strength else "n/a"

        log_print("\n=========================================================")
        log_print(f"Game {game_number} Started! {white_name} (White) vs {black_name} (Black)")
        log_print(f"Config: V5 Depth={V5_DEPTH} (Endgame={args.endgame_depth}), SF Depth={sf_depth}, SF LimitStrength={limit_strength}, SF ELO={sf_elo}\n")

        while not board.is_game_over():
            move_number = board.fullmove_number
            is_v5_turn = (board.turn == chess.WHITE and v5_is_white) or (board.turn == chess.BLACK and not v5_is_white)
            color_str = "White" if board.turn == chess.WHITE else "Black"

            if is_v5_turn:
                log_print(f"**Move {move_number} (V5 - {color_str})**")
                start_time = time.time()
                move_str, info = get_engine_move(board, memory)
                time_taken = time.time() - start_time

                try:
                    move = board.parse_san(move_str)
                except ValueError:
                    move = chess.Move.from_uci(move_str)

                fen_before = board.fen()
                board.push(move)

                reasoning = info.get('scenario', info.get('reason', 'Unknown'))
                log_print(f"- **V5 Plays:** `{move_str}`")
                log_print(f"- **Reasoning:** {reasoning}")
                log_print(f"- **Time Taken:** {time_taken:.3f}s\n")

                if commentator is not None:
                    insert_index = len(log_content)
                    commentator.add_move(insert_index, fen_before, move_str, info.get("trace"))
            else:
                log_print(f"**Move {move_number} (Stockfish - {color_str})**")
                result = engine.play(board, sf_limit)
                board.push(result.move)
                log_print(f"- **Stockfish Plays:** `{result.move}`\n")

        log_print("\nGame Over!")
        log_print(f"Result: {board.result()}")

        if commentator is not None:
            commentator.stop()
            comments_dict = commentator.get_commentaries()
            for idx in sorted(comments_dict.keys(), reverse=True):
                log_content.insert(idx, f"- **LLM Commentary:** {comments_dict[idx]}\n")

        game = chess.pgn.Game()
        game.headers["Event"] = f"SBP Engine Arena V5 vs Stockfish - Game {game_number}"
        game.headers["Site"] = "?"
        game.headers["Date"] = datetime.datetime.now().strftime("%Y.%m.%d")
        game.headers["Round"] = str(game_number)
        game.headers["White"] = white_name
        game.headers["Black"] = black_name
        game.headers["Result"] = board.result()

        node = game
        for move in board.move_stack:
            node = node.add_variation(move)

        log_print("\n## Full Game PGN\n```pgn")
        log_print(str(game))
        log_print("```\n")

        with open(args.log, "a") as f:
            f.write("\n\n" + "="*50 + "\n")
            f.write(f"Game {game_number} played on {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("="*50 + "\n")
            f.write("\n".join(log_content))
            f.write("\n")

        print(f"\n[Game {game_number} log saved to {args.log}]")
    finally:
        engine.quit()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Play the SBP engine against Stockfish and append Markdown game logs "
                    "(the E1 calibration game loop).",
    )
    opponent = parser.add_mutually_exclusive_group(required=True)
    opponent.add_argument("--elo", type=int, metavar="N",
                          help="Stockfish with UCI_LimitStrength at Elo N, "
                               f"{STOCKFISH_MOVE_TIME:g} s per move (the paper's calibration setting)")
    opponent.add_argument("--depth", type=int, metavar="N",
                          help="Stockfish at full strength searching to fixed depth N")
    parser.add_argument("--games", type=int, default=1, metavar="N",
                        help="number of games; SBP plays White in odd-numbered games (default: 1)")
    parser.add_argument("--endgame-depth", type=int, default=8, metavar="N",
                        help="SBP search depth with 10 or fewer pieces (default: 8, the E1 setting; "
                             f"the engine default is {EngineConfig.ENDGAME_SEARCH_DEPTH})")
    parser.add_argument("--commentary", action="store_true",
                        help="live LLM commentary via Groq (off by default; needs GROQ_API_KEY)")
    parser.add_argument("--seed", type=int, default=None,
                        help="seed for Python's random module, which picks among opening-book moves")
    parser.add_argument("--log", metavar="PATH", default=None,
                        help="Markdown log file to append to (default: game_logs_<ELO>.md "
                             "with --elo, game_logs.md with --depth, in the current directory)")
    args = parser.parse_args(argv)

    if args.games < 1:
        parser.error("--games must be at least 1")
    if args.log is None:
        args.log = f"game_logs_{args.elo}.md" if args.elo is not None else "game_logs.md"
    if args.commentary:
        from dotenv import load_dotenv
        load_dotenv()
        if not os.getenv("GROQ_API_KEY"):
            parser.error("--commentary needs GROQ_API_KEY (environment or .env)")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.seed is not None:
        random.seed(args.seed)
    for i in range(1, args.games + 1):
        v5_is_white = (i % 2 != 0)
        play_one_game(i, v5_is_white, args)


if __name__ == "__main__":
    sys.exit(main())
