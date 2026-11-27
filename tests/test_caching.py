from sbp_engine.core import DualBoard
import chess

from sbp_engine.core import EngineMemory, static_exchange_evaluation

def test_see_caches_results():
    """Test that calculating SEE caches its results and retrieves them rather than recalculating."""
    board = DualBoard("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1")
    memory = EngineMemory()
    square = chess.E4
    attacker_color = chess.BLACK
    
    # First call to compute and cache
    val1 = static_exchange_evaluation(board, square, attacker_color, memory)
    
    cache_key = (board._transposition_key(), square, attacker_color)
    assert cache_key in memory.see_cache, "SEE result was not cached"
    assert memory.see_cache[cache_key] == val1
    
    # Now set a dummy value in the cache to verify it uses the cache
    dummy_value = 12345
    memory.see_cache[cache_key] = dummy_value
    
    val2 = static_exchange_evaluation(board, square, attacker_color, memory)
    assert val2 == dummy_value, "SEE did not retrieve the cached result"

def test_legal_move_caching():
    """Test that legal move caching in memory object works correctly."""
    board = DualBoard()
    memory = EngineMemory()
    
    memory.update_ply_state(board)
    
    assert list(memory.cached_legal_moves) == list(board.legal_moves), "Legal moves were not cached correctly"
