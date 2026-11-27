from sbp_engine.core import DualBoard
import chess
from sbp_engine.threads.generators import prophylactic_defense
from sbp_engine.core import EngineMemory

def test_true_prophylaxis_xray():
    """
    Test that the true prophylaxis bitboard logic successfully detects an X-ray 
    and proposes a reinforcing block.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.A8, chess.Piece(chess.KING, chess.BLACK)) # Our king
    board.set_piece_at(chess.A1, chess.Piece(chess.ROOK, chess.WHITE)) # Enemy rook
    board.set_piece_at(chess.A4, chess.Piece(chess.PAWN, chess.BLACK)) # Our blocking pawn
    board.set_piece_at(chess.B1, chess.Piece(chess.KNIGHT, chess.BLACK)) # Our knight
    
    board.turn = chess.BLACK
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    generator = prophylactic_defense(board, memory)
    events = []
    try:
        sync_obj = next(generator)
        events = sync_obj.get("request", []) if sync_obj else []
    except StopIteration:
        pass
        
    san_moves = [e.name for e in events if "Blocking open lines/diagonals" in e.data.get("scenario", "")]
    assert "Na3" in san_moves, f"Expected Na3 to be proposed as true prophylaxis. Got: {san_moves}"

def test_true_prophylaxis_capture():
    """
    Test that capturing the X-raying slider is also considered a valid prophylactic block.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.A8, chess.Piece(chess.KING, chess.BLACK))
    board.set_piece_at(chess.A1, chess.Piece(chess.ROOK, chess.WHITE))
    board.set_piece_at(chess.A4, chess.Piece(chess.PAWN, chess.BLACK))
    board.set_piece_at(chess.B3, chess.Piece(chess.KNIGHT, chess.BLACK))
    
    board.turn = chess.BLACK
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    generator = prophylactic_defense(board, memory)
    events = []
    try:
        sync_obj = next(generator)
        events = sync_obj.get("request", []) if sync_obj else []
    except StopIteration:
        pass
        
    san_moves = [e.name for e in events]
    assert "Nxa1" in san_moves, f"Expected Nxa1 to be proposed. Got: {san_moves}"
