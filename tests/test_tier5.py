from sbp_engine.core import DualBoard
from sbp_engine.threads.generators import control_open_files
from sbp_engine.core import EngineMemory

def test_semi_open_files():
    """
    Test that semi-open files are detected.
    """
    # White Rook on e1, Black pawn on e5, no White pawn on e-file
    board = DualBoard("rnbqkbnr/pppp1ppp/8/4p3/8/8/PPPP1PPP/RNBQR1K1 w kq - 0 1")
    memory = EngineMemory()
    memory.cached_legal_moves = list(board.legal_moves)
    
    generator = control_open_files(board, memory)
    events = []
    try:
        sync_obj = next(generator)
        events = sync_obj.get("request", []) if sync_obj else []
    except StopIteration:
        pass
        
    scenarios = [e.data.get("scenario", "") for e in events]
    assert any("semi-open e-file" in s for s in scenarios), f"Expected semi-open e-file, got {scenarios}"
