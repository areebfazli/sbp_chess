from sbp_engine.core import DualBoard
import chess
from sbp_engine.threads.calculators import (
    evade_threats,
    calculate_tactics,
    pin_and_skewer_detection
)
from sbp_engine.core import EngineMemory

def test_evade_threats():
    """
    Test that a piece under attack with positive SEE is rescued.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.A1, chess.Piece(chess.KING, chess.WHITE))
    board.set_piece_at(chess.A8, chess.Piece(chess.KING, chess.BLACK))
    
    # White Knight on e4, attacked by Black Pawn on d5
    board.set_piece_at(chess.E4, chess.Piece(chess.KNIGHT, chess.WHITE))
    board.set_piece_at(chess.D5, chess.Piece(chess.PAWN, chess.BLACK))
    
    board.turn = chess.WHITE
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    generator = evade_threats(board, memory)
    events = []
    try:
        sync_obj = next(generator)
        events = sync_obj.get("request", []) if sync_obj else []
    except StopIteration:
        pass
        
    san_moves = [e.name for e in events if "Rescuing knight" in e.data.get("scenario", "")]
    # Moving knight to g3 is safe
    assert "Ng3" in san_moves, f"Expected Ng3 to be proposed to evade threat. Got: {san_moves}"
    # Moving knight to f6 is safe too, so Nf6 should be in there.
    assert "Nf6" in san_moves, f"Expected Nf6 to be proposed to evade threat. Got: {san_moves}"

def test_calculate_tactics_forcing_moves():
    """
    Test that the calculate_tactics thread identifies winning sequences via C++ quiescence.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.A1, chess.Piece(chess.KING, chess.WHITE))
    board.set_piece_at(chess.G8, chess.Piece(chess.KING, chess.BLACK))
    
    # White Rook on e4, Black Queen on e8
    board.set_piece_at(chess.E4, chess.Piece(chess.ROOK, chess.WHITE))
    board.set_piece_at(chess.E8, chess.Piece(chess.QUEEN, chess.BLACK))
    
    board.turn = chess.WHITE
    memory = EngineMemory()
    memory.update_ply_state(board)
    
    thread = calculate_tactics(board, memory)
    stmt = next(thread)
    
    requests = stmt.get('request', [])
    san_moves = [req.name for req in requests]
    
    # White captures Queen with Rook (Rxe8+). Queen is 9 points.
    assert "Rxe8+" in san_moves, f"Expected Rxe8+ to be proposed as a forcing sequence. Got: {san_moves}"

def test_pin_and_skewer_detection():
    """
    Test that moving a piece to create a pin is detected.
    """
    board = DualBoard(None)
    board.set_piece_at(chess.A1, chess.Piece(chess.KING, chess.WHITE))
    board.set_piece_at(chess.A8, chess.Piece(chess.KING, chess.BLACK))
    
    # Black King on g8, Black Queen on e6
    board.set_piece_at(chess.G8, chess.Piece(chess.KING, chess.BLACK))
    board.set_piece_at(chess.E6, chess.Piece(chess.QUEEN, chess.BLACK))
    # Remove A8 king to avoid two kings
    board.remove_piece_at(chess.A8)
    
    # White Bishop on b5.
    board.set_piece_at(chess.B5, chess.Piece(chess.BISHOP, chess.WHITE))
    
    board.turn = chess.WHITE
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    generator = pin_and_skewer_detection(board, memory)
    events = []
    try:
        sync_obj = next(generator)
        events = sync_obj.get("request", []) if sync_obj else []
    except StopIteration:
        pass
        
    san_moves = [e.name for e in events if e.data.get("scenario", "").startswith("create_pin_skewer")]
    
    # Moving Bishop to c4 would pin the Queen on e6 against King on g8? No, g8-e6-c4 is a diagonal!
    # Wait, e6 is light square. g8 is light square.
    # c4 is light square.
    # So Bc4 pins Queen to King!
    assert "Bc4" in san_moves, f"Expected Bc4 to be detected as creating a pin/skewer. Got: {san_moves}"
