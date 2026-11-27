"""Build the corrected engine evidence (evidence.json) from the original UCI log; no API calls.

This folder was the input stage of a second 40-packet audit (api-review-v2) whose packets,
calibration questions and runner are not shipped; only the evidence step, which every judge
packet of the paper used, is kept here. manifest.json is that audit's frozen record.
"""
from pathlib import Path
import copy
import hashlib
import json
import re
import chess

ROOT = Path(__file__).resolve().parent          # evidence/corrected (was chessgpt-verification/api-review-v2)
OLD = ROOT.parents[1]                            # experiments/explanation_eval (was chessgpt-verification)


def canonical(value):
    return json.dumps(value, indent=2) + "\n"


def material(board):
    return {name: {chess.piece_name(piece): len(board.pieces(piece, colour))
                   for piece in range(1, 7)}
            for name, colour in (("white", chess.WHITE), ("black", chess.BLACK))}


def completed_searches():
    """Parse the final non-bound UCI result before each bestmove.

    Values are converted immediately to White POV. The returned entry schema is
    intentionally the same as the original engine-evidence entries.
    """
    fen = None
    requested_multipv = 1
    latest, result = {}, {}
    for raw in (OLD / "evidence/original/uci.log").read_text().splitlines():
        if raw.startswith("> setoption name MultiPV value "):
            requested_multipv = int(raw.rsplit(" ", 1)[1])
        elif raw.startswith("> position fen "):
            fen = raw[len("> position fen "):]
            if not chess.Board(fen).is_valid():
                raise ValueError(f"Invalid FEN in UCI log: {fen}")
        elif raw.startswith("> go nodes "):
            latest = {}
        elif (raw.startswith("< info depth ") and " score " in raw and " pv " in raw
              and "lowerbound" not in raw and "upperbound" not in raw):
            line = raw[2:]
            score = re.search(r"\bscore (cp|mate) (-?\d+)", line)
            depth = re.search(r"\bdepth (\d+)", line)
            if not (fen and score and depth):
                continue
            def number(name, default=None):
                found = re.search(r"\b" + name + r" (-?\d+)", line)
                return int(found.group(1)) if found else default
            board = chess.Board(fen)
            raw_value = int(score.group(2))
            white_value = raw_value if board.turn else -raw_value
            pv_uci = line.split(" pv ", 1)[1].split()
            pv_san = []
            for uci in pv_uci:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    raise ValueError(f"Illegal PV move {uci} from {fen}")
                pv_san.append(board.san(move))
                board.push(move)
            index = number("multipv", 1)
            latest[index] = {
                "centipawns_white": white_value if score.group(1) == "cp" else None,
                "mate_moves_white": white_value if score.group(1) == "mate" else None,
                "depth": int(depth.group(1)),
                "seldepth": number("seldepth"), "nodes": number("nodes"),
                "time_seconds": number("time", 0) / 1000,
                "pv_san": pv_san, "pv_uci": pv_uci,
                "score_bound": "exact_search_score",
                "material_at_pv_end": material(board), "pv_final_fen": board.fen(),
                "pv_ends_in_checkmate": board.is_checkmate(),
            }
        elif raw.startswith("< bestmove "):
            expected = set(range(1, requested_multipv + 1))
            if not latest or not expected.issubset(latest):
                raise ValueError(f"Incomplete completed MultiPV {requested_multipv} for {fen}")
            result[(fen, requested_multipv)] = copy.deepcopy(latest)
    return result


def build_evidence():
    source_path = OLD / "evidence/original/engine_evidence.json"
    source = json.loads(source_path.read_text())
    searches = completed_searches()
    evidence = copy.deepcopy(source)
    evidence["schema"] = "chessgpt-api-review-v2-engine-evidence-v1"
    evidence["source_engine_evidence_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    evidence["replacement_note"] = (
        "All engine_initial and legal engine_after_move entries are the final completed "
        "non-bound UCI estimates. Scores use White's perspective; finite engine estimates "
        "remain evidence rather than proofs.")
    for case in evidence["cases"]:
        case["engine_initial"] = [copy.deepcopy(searches[(case["starting_fen"], 3)][n]) for n in (1, 2, 3)]
        for role in ("considered", "selected"):
            detail = case[role + "_evidence"]
            if detail.get("legal"):
                detail["engine_after_move"] = [copy.deepcopy(
                    searches[(detail["after"]["fen"], 1)][1])]
    return evidence


def main():
    """Rebuild evidence.json. Writes it only if it is missing; an existing file must be identical."""
    content = canonical(build_evidence())
    path = ROOT / "evidence.json"
    if path.exists():
        if path.read_text() != content:
            raise RuntimeError("Rebuilt evidence differs from the shipped evidence.json; refusing to overwrite")
        print("evidence.json: rebuilt byte-identically (20 cases).")
        return
    path.write_text(content)
    print("evidence.json written (20 cases).")


if __name__ == "__main__":
    main()
