from sbp_engine.core import DualBoard
import chess
from sbp_engine.core import get_total_threat, get_unavoidable_threat, EngineMemory

def test_threat_evaluation():
    """
    Test that get_unavoidable_threat properly ignores pieces that have a safe escape square,
    while get_total_threat blindly counts all attacked pieces.
    This validates the asymmetrical static evaluation heuristic from Fix 1.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.E8, chess.Piece(chess.KING, chess.BLACK))
    board.set_piece_at(chess.D5, chess.Piece(chess.QUEEN, chess.BLACK))
    board.set_piece_at(chess.E4, chess.Piece(chess.PAWN, chess.WHITE)) # Pawn attacks Queen
    
    board.turn = chess.BLACK
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    total = get_total_threat(board, chess.BLACK, memory)
    assert total >= 9, f"Total threat should be at least 9, got {total}"
    
    unavoidable = get_unavoidable_threat(board, chess.BLACK, memory)
    assert unavoidable == 0, f"Unavoidable threat should be 0, got {unavoidable}"
