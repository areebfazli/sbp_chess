from sbp_engine.core import DualBoard

from sbp_engine.threads.calculators import calculate_tactics
from sbp_engine.threads.generators import push_passed_pawns
from sbp_engine.core import EngineMemory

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

def test_checkmating_nets_kq_vs_k():
    """
    Test that calculate_tactics correctly finds a mate-in-2 or basic checkmating net.
    Setup: White King on a1, White Queen on b2. Black King on h1.
    White to move. Qb8 or similar is mate in 2.
    Actually, let's set up a mate in 1.
    White King on f2, White Queen on b2. Black King on h1. 
    White to move.
    """
    # Mate in 1: Qh2# or Qg2#
    board = DualBoard("8/8/8/8/8/5K2/1Q6/7k w - - 0 1")
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    events = extract_events(calculate_tactics(board, memory))
    moves = [e.name for e in events]
    
    assert "Qg2#" in moves or "Qh2#" in moves or "Qb1#" in moves, f"Engine should find mate in 1, got {moves}"

def test_pawn_promotion_threads():
    """
    Test that push_passed_pawns identifies and pushes passed pawns towards promotion.
    """
    # White pawn on h6. Black king on a8.
    board = DualBoard("k7/7P/8/8/8/8/8/K7 w - - 0 1")
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    events = extract_events(push_passed_pawns(board, memory))
    moves = [e.name for e in events]
    scenarios = [e.data.get("scenario", "") for e in events]
    
    # Check that h8=Q is proposed. The pawn move is h7-h8=Q, which is h8=Q in SAN.
    assert any("h8=Q" in m for m in moves), f"Expected pawn promotion to be proposed, got {moves}"
    assert any("push_passed_pawns" in s for s in scenarios)
