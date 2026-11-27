from sbp_engine.core import DualBoard
import chess

def test_quiescence_avoids_horizon_blunder():
    # White to move. Capture chain: Qxd5 Qxd5 Rxd5 winning a pawn.
    # Without QS, search would stop at depth -2 (after Qxd5 Qxd5), making White think they lost a Queen.
    # With QS, it searches until quiet, seeing the Rxd5 recapture.
    # To avoid threat/structure double-counting, we give Black another pawn so it isn't isolated.
    board = DualBoard("3k4/8/8/q2p1p2/3Q4/8/8/3R2K1 w - - 0 1")
    
    # Run the C++ quiescence search from the root
    score = board.cpp_engine.quiescence(
        alpha=-float('inf'), 
        beta=float('inf'), 
        is_maximizing=True, 
        my_color=bool(chess.WHITE), 
    )
    
    # Score should be positive (White is up a pawn and a rook vs nothing)
    assert score > 0, f"Expected positive score (White won material), got {score}"
