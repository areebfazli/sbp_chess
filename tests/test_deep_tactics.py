from sbp_engine.core import DualBoard
import chess


def cpp_search_pv(board, depth):
    """Run the C++ alpha-beta search; return (score, [best_move]) or (score, [])."""
    score, best_move_str = board.cpp_engine.search(depth)
    best_move = chess.Move.from_uci(best_move_str) if best_move_str else None
    return score, [best_move] if best_move else []

def test_mate_in_3_black():
    """
    Test that the engine correctly calculates a forced mate in 3 for Black.
    The FEN represents a position where Black has a forced mate in 3.
    """
    # Famous mate in 3 puzzle (Black to move)
    # 1... Qd1+ 2. Kxd1 Bg4+ 3. Ke1/Kc1 Rd1#
    fen = "1k1r4/pp1b1R2/3q2pp/4p3/2B5/4Q3/PPP2B2/2K5 b - - 0 1"
    board = DualBoard(fen)
    
    best_score = -10000
    best_pv = []
    for move in board.legal_moves:
        board.push(move)
        score, pv = cpp_search_pv(board, 4)
        board.pop()
        if score > best_score:
            best_score = score
            best_pv = [move] + pv
    
    assert best_score == 9999, f"Expected mate score 9999, but got {best_score}. PV: {best_pv}"
    assert len(best_pv) > 0, "Expected a PV sequence, but got empty list."
    
    # Optionally, verify the first move of the forced mate
    assert best_pv[0] == chess.Move.from_uci("d6d1"), f"Expected first move to be d6d1 (Qd1+), but got {best_pv[0]}"

def test_mate_in_4_white():
    """
    Test that the engine correctly calculates a forced mate in 4 for White.
    The FEN represents a position where White has a forced mate in 4.
    """
    # Forced mate in 4 (White to move)
    # 1. Rxf7+ Rg7 2. Rxg7+ Kh8 (or similar forced sequences)
    fen = "r5rk/5p1p/5R2/4B3/8/8/7P/7K w - - 0 1"
    board = DualBoard(fen)
    
    best_score = -10000
    best_pv = []
    for move in board.legal_moves:
        board.push(move)
        score, pv = cpp_search_pv(board, 6)
        board.pop()
        if score > best_score:
            best_score = score
            best_pv = [move] + pv
    
    assert best_score == 9999, f"Expected mate score 9999, but got {best_score}. PV: {best_pv}"
    assert len(best_pv) > 0, "Expected a PV sequence, but got empty list."
