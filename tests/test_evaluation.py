from sbp_engine.core import DualBoard
import chess
from sbp_engine.core import get_pawn_structure_score

def test_pst_knight():
    # Knight in the center (e4) should score higher than on the edge (a4)
    board_center = DualBoard("4k3/8/8/8/4N3/8/8/4K3 w - - 0 1")
    board_edge = DualBoard("4k3/8/8/8/N7/8/8/4K3 w - - 0 1")
    
    score_center = board_center.cpp_engine.evaluate(bool(chess.WHITE))
    score_edge = board_edge.cpp_engine.evaluate(bool(chess.WHITE))
    
    assert score_center > score_edge, f"Expected center knight to score higher. Center: {score_center}, Edge: {score_edge}"

def test_pawn_structure_doubled_isolated():
    # White pawns on a3, a4 (doubled, isolated)
    board_bad = DualBoard("4k3/p6p/8/8/P7/P7/8/4K3 w - - 0 1")
    score_bad = get_pawn_structure_score(board_bad, chess.WHITE)
    
    # White pawns on a2, b2 (connected, not doubled)
    board_good = DualBoard("4k3/8/8/8/8/8/PP6/4K3 w - - 0 1")
    score_good = get_pawn_structure_score(board_good, chess.WHITE)
    
    assert score_bad < score_good, f"Expected bad pawn structure to score lower. Bad: {score_bad}, Good: {score_good}"
    
def test_king_safety_middlegame():
    # In middlegame, King wants to be tucked away (e.g., g1) rather than e4
    # Full board (npm >= 24) ensures phase = 0.0 (middlegame)
    board_safe = DualBoard("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQ1RK1 w kq - 0 1")
    board_unsafe = DualBoard("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P1K1/2N2N2/PPPP1PPP/R1BQ1R2 w kq - 0 1")
    
    score_safe = board_safe.cpp_engine.evaluate(bool(chess.WHITE))
    score_unsafe = board_unsafe.cpp_engine.evaluate(bool(chess.WHITE))
    
    assert score_safe > score_unsafe, "Expected safe king to score higher in middlegame."

def test_king_activity_endgame():
    # In endgame, King wants to be active in the center
    # Kings only -> npm = 0, phase = 1.0 (endgame)
    board_active = DualBoard("4k3/8/8/8/4K3/8/8/8 w - - 0 1")
    board_passive = DualBoard("4k3/8/8/8/8/8/8/7K w - - 0 1")
    
    score_active = board_active.cpp_engine.evaluate(bool(chess.WHITE))
    score_passive = board_passive.cpp_engine.evaluate(bool(chess.WHITE))
    
    assert score_active > score_passive, "Expected active king to score higher in endgame."
