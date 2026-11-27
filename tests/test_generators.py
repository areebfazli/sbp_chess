from sbp_engine.core import DualBoard
from sbp_engine.threads.generators import (
    defend_pieces,
    attack_king_sector,
    prophylactic_defense
)

class DummyMemory:
    def __init__(self, board):
        self.cached_legal_moves = list(board.legal_moves)
        self.active_plan = None
        self.plan_target_square = None
        self.plan_piece_type = None

def extract_events(generator):
    events = []
    try:
        sync_obj = next(generator)
        if sync_obj is not None:
            req = getattr(sync_obj, "request", None)
            if hasattr(sync_obj, "get") and not req:
                req = sync_obj.get("request")
                
            if req is not None:
                if isinstance(req, list):
                    events.extend(req)
                else:
                    events.append(req)
    except StopIteration:
        pass
    return events

def test_defend_pieces():
    # Setup: White knight on e4, attacked by Black pawn on d5, undefended by White.
    board = DualBoard("4k3/8/8/3p4/4N3/8/8/4K3 w - - 0 1")
    memory = DummyMemory(board)
    events = extract_events(defend_pieces(board, memory))
    assert len(events) > 0
    scenarios = [e.data.get("scenario", "") if hasattr(e, "data") else "" for e in events]
    assert all("defend_pieces" in s for s in scenarios)
    moves = [e.name for e in events]
    assert "Nc5" in moves

def test_attack_king_sector():
    # Setup: Black King on g8. White has a Knight on c4 that can move to e5 to attack f7 (part of king sector).
    board = DualBoard("6k1/8/8/8/2N5/8/8/4K3 w - - 0 1") 
    memory = DummyMemory(board)
    events = extract_events(attack_king_sector(board, memory))
    moves = [e.name for e in events]
    assert "Ne5" in moves

def test_attack_king_sector_pawn_storm():
    # Setup: Opposite castled positions.
    # White King on g1, Black King on c8.
    board = DualBoard("2kr4/8/8/8/8/8/P7/6K1 w - - 0 1")
    memory = DummyMemory(board)
    events = extract_events(attack_king_sector(board, memory))
    moves = [e.name for e in events]
    scenarios = [e.data.get("scenario", "") if hasattr(e, "data") else "" for e in events]
    # Pawn storm on queenside (a2-a3 or a2-a4)
    assert "a3" in moves or "a4" in moves
    assert any("Pawn Storm" in s for s in scenarios)

def test_prophylactic_defense_mobility():
    # Setup: Black bishop on g7 has max mobility. White can play d4 to reduce it.
    board = DualBoard("6k1/6b1/8/8/8/8/3P4/4K3 w - - 0 1")
    memory = DummyMemory(board)
    events = extract_events(prophylactic_defense(board, memory))
    moves = [e.name for e in events]
    scenarios = [e.data.get("scenario", "") if hasattr(e, "data") else "" for e in events]
    assert "d4" in moves
    assert any("mobility" in s for s in scenarios)

def test_prophylactic_defense_xray():
    # Setup: White King on e1. Black Rook on e8.
    # White Knight on e4. White Bishop on c3. White to move.
    # The Bishop can move to d2 or e5 (within the X-ray path of the Rook to the King).
    board = DualBoard("4r3/8/8/8/4N3/2B5/8/4K3 w - - 0 1")
    memory = DummyMemory(board)
    events = extract_events(prophylactic_defense(board, memory))
    moves = [e.name for e in events]
    scenarios = [e.data.get("scenario", "") if hasattr(e, "data") else "" for e in events]
    assert "Be5" in moves or "Bd2" in moves
    assert any("Blocking open lines/diagonals" in s for s in scenarios)

def test_punish_bad_bishop():
    from sbp_engine.threads.generators import punish_bad_bishop
    # Setup: Black has a light-squared bishop on c8, blocked by its own pawns on b7, d7, f7, h7.
    # White has a Knight on b6 that can capture a Black Knight on d5 or the Bad Bishop on c8.
    board = DualBoard("2b1k3/pppppppp/1N6/3n4/8/8/PPPPPPPP/4K3 w - - 0 1")
    memory = DummyMemory(board)
    events = extract_events(punish_bad_bishop(board, memory))
    moves = [e.name for e in events]
    scenarios = [e.data.get("scenario", "") if hasattr(e, "data") else "" for e in events]
    
    assert len(events) > 0
    
    # Pawns should be placed on the opposite color (dark squares).
    # b4 puts pawn on dark square (file 1 + rank 3 = 4 even)
    assert "b4" in moves
    # b3 puts pawn on light square (file 1 + rank 2 = 3 odd)
    assert "b3" not in moves
    
    # Trading good pieces should be requested (Nxd5)
    assert "Nxd5" in moves
    
    # Capturing the bad bishop itself should NOT be requested
    assert "Nxc8" not in moves
    
    assert any("Restricting Bad Bishop" in s for s in scenarios)
    assert any("Trade Good for Good" in s for s in scenarios)

