from sbp_engine.core import DualBoard
import chess
from unittest.mock import patch

from sbp_engine.threads.blockers import (
    prevent_blunders,
    prevent_king_shield_weakness,
    prevent_center_surrender,
    repetition_tracking,
    prevent_stalemate,
    preserve_bishop_pair
)

class MockMemory:
    def __init__(self, board):
        self.cached_legal_moves = list(board.legal_moves)
        self.sound_sacrifices = set()
        self.move_history = []

def get_blocked_moves(generator_func, board, memory):
    gen = generator_func(board, memory)
    try:
        sync_kwargs = next(gen)
    except StopIteration:
        return set()
        
    if sync_kwargs is None:
        return set()
        
    return set(sync_kwargs.get('semantic_reasons', {}).keys())

def test_prevent_blunders_suicide():
    board = DualBoard("8/8/8/8/3Q4/8/8/K1k5 w - - 0 1")
    memory = MockMemory(board)
    
    with patch('sbp_engine.threads.blockers.get_unavoidable_threat', return_value=0), \
         patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=1):
        blocked = get_blocked_moves(prevent_blunders, board, memory)
        assert "Qe5" in blocked

def test_prevent_blunders_capture_not_suicide():
    board = DualBoard("8/8/8/2p5/3Q4/8/8/K1k5 w - - 0 1")
    memory = MockMemory(board)
    
    with patch('sbp_engine.threads.blockers.get_unavoidable_threat', return_value=0), \
         patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=1):
        blocked = get_blocked_moves(prevent_blunders, board, memory)
        assert "Qxc5" not in blocked

def test_prevent_blunders_allows_mate():
    board = DualBoard("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    memory = MockMemory(board)
    
    with patch('sbp_engine.threads.blockers.get_unavoidable_threat', return_value=0), \
         patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=-1), \
         patch('sbp_engine.core.DualBoard.is_checkmate', return_value=True):
        blocked = get_blocked_moves(prevent_blunders, board, memory)
        assert "e4" in blocked
        assert "Nf3" in blocked

def test_prevent_blunders_tactical_loss():
    board = DualBoard("8/8/8/8/4P3/8/8/K1k5 w - - 0 1")
    memory = MockMemory(board)
    
    def mock_threat(b, color, m):
        return 5 if len(b.move_stack) > 0 else 0

    with patch('sbp_engine.threads.blockers.get_unavoidable_threat', side_effect=mock_threat), \
         patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=-1):
        blocked = get_blocked_moves(prevent_blunders, board, memory)
        assert "e5" in blocked

def test_prevent_blunders_sound_sacrifice():
    board = DualBoard("8/8/8/8/4P3/8/8/K1k5 w - - 0 1")
    memory = MockMemory(board)
    memory.sound_sacrifices.add("e5")
    
    def mock_threat(b, color, m):
        return 5 if len(b.move_stack) > 0 else 0

    with patch('sbp_engine.threads.blockers.get_unavoidable_threat', side_effect=mock_threat), \
         patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=-1):
        blocked = get_blocked_moves(prevent_blunders, board, memory)
        assert "e5" not in blocked

def test_prevent_king_shield_weakness_kingside():
    board = DualBoard("8/8/8/8/8/8/5PPP/5RK1 w - - 0 1")
    board.set_piece_at(chess.D1, chess.Piece(chess.QUEEN, chess.WHITE))
    board.set_piece_at(chess.D8, chess.Piece(chess.QUEEN, chess.BLACK))
    
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_king_shield_weakness, board, memory)
    
    assert "f3" in blocked
    assert "g3" in blocked
    assert "h3" in blocked

def test_prevent_king_shield_weakness_queenside():
    board = DualBoard("8/8/8/8/8/8/PPP5/2KR4 w - - 0 1")
    board.set_piece_at(chess.E1, chess.Piece(chess.QUEEN, chess.WHITE))
    board.set_piece_at(chess.E8, chess.Piece(chess.QUEEN, chess.BLACK))
    
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_king_shield_weakness, board, memory)
    
    assert "a3" in blocked
    assert "b3" in blocked
    assert "c3" in blocked

def test_prevent_king_shield_weakness_attacked_pawn():
    board = DualBoard("5r2/8/8/8/8/8/5PPP/5RK1 w - - 0 1")
    board.set_piece_at(chess.D1, chess.Piece(chess.QUEEN, chess.WHITE))
    board.set_piece_at(chess.D8, chess.Piece(chess.QUEEN, chess.BLACK))
    
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_king_shield_weakness, board, memory)
    
    assert "f3" not in blocked
    assert "f4" not in blocked
    assert "g3" in blocked

def test_prevent_king_shield_weakness_no_queens():
    board = DualBoard("8/8/8/8/8/8/5PPP/5RK1 w - - 0 1")
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_king_shield_weakness, board, memory)
    
    assert "f3" not in blocked
    assert "g3" not in blocked
    assert "h3" not in blocked

def test_prevent_king_shield_weakness_black():
    board = DualBoard("5rk1/5ppp/8/8/8/8/8/K7 b - - 0 1")
    board.set_piece_at(chess.D1, chess.Piece(chess.QUEEN, chess.WHITE))
    board.set_piece_at(chess.D8, chess.Piece(chess.QUEEN, chess.BLACK))
    
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_king_shield_weakness, board, memory)
    
    assert "f6" in blocked
    assert "g6" in blocked
    assert "h6" in blocked

def test_prevent_center_surrender():
    board = DualBoard("8/8/8/2p5/3P4/8/8/K1k5 w - - 0 11")
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_center_surrender, board, memory)
    assert "dxc5" in blocked


def test_repetition_tracking():
    board = DualBoard("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    board.remove_piece_at(chess.A8) # White is winning
    memory = MockMemory(board)
    
    def mock_rep():
        return len(board.move_stack) > 0 and board.move_stack[-1] == chess.Move.from_uci("g1f3")
        
    with patch('sbp_engine.core.DualBoard.can_claim_threefold_repetition', side_effect=mock_rep):
        blocked = get_blocked_moves(repetition_tracking, board, memory)
        assert "Nf3" in blocked

def test_prevent_stalemate():
    board = DualBoard("7k/5K2/8/8/8/8/2Q5/8 w - - 0 1")
    memory = MockMemory(board)
    blocked = get_blocked_moves(prevent_stalemate, board, memory)
    assert "Qg6" in blocked

def test_preserve_bishop_pair():
    board = DualBoard("8/8/8/3n4/2B5/8/8/KBBk4 w - - 0 1")
    board.set_piece_map({
        chess.A1: chess.Piece(chess.KING, chess.WHITE),
        chess.A8: chess.Piece(chess.KING, chess.BLACK),
        chess.C4: chess.Piece(chess.BISHOP, chess.WHITE),
        chess.C1: chess.Piece(chess.BISHOP, chess.WHITE),
        chess.D5: chess.Piece(chess.KNIGHT, chess.BLACK),
        chess.E6: chess.Piece(chess.PAWN, chess.BLACK)
    })
    memory = MockMemory(board)
    
    with patch('sbp_engine.threads.blockers.static_exchange_evaluation', return_value=3):
        blocked = get_blocked_moves(preserve_bishop_pair, board, memory)
        assert "Bxd5+" in blocked

