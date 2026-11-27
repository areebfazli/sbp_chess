from sbp_engine.core import DualBoard
import pytest
import bppy as bp
from sbp_engine.strategy import ConflictPriorityStrategy
from sbp_engine.core import EngineMemory

@pytest.fixture
def memory():
    return EngineMemory()

@pytest.fixture
def standard_board():
    return DualBoard()

def test_conflict_priority_strategy_initialization(standard_board, memory):
    """Test that the strategy initializes with correct game phases and priority maps."""
    strategy = ConflictPriorityStrategy(standard_board, memory)
    assert strategy.priority_map["control_center"] == 12
    
    # 12+ moves triggers midgame
    mid_board = DualBoard()
    mid_board.fullmove_number = 15
    strategy_midgame = ConflictPriorityStrategy(mid_board, memory)
    assert strategy_midgame.priority_map["rooks_to_seventh_rank"] == 11.5
    
    # Few pieces triggers endgame
    end_board = DualBoard("8/8/8/8/4k3/8/8/4K3 w - - 0 1")
    strategy_endgame = ConflictPriorityStrategy(end_board, memory)
    assert strategy_endgame.priority_map["improve_pawn_structure"] == 12

def test_handles_conflicting_proposals(standard_board, memory):
    """Test that the strategy correctly filters out blocked events and records the rejection reason."""
    strategy = ConflictPriorityStrategy(standard_board, memory)
    
    e4_event = bp.BEvent("e4", {"scenario": "control_center"})
    d4_event = bp.BEvent("d4", {"scenario": "control_center"})
    
    # One thread requests e4 and d4, another blocks d4
    statements = [
        {"request": [e4_event, d4_event]},
        {"block": [d4_event], "semantic_reasons": {"d4": "blocks_bishop"}}
    ]
    
    selected = strategy.select(statements)
    
    assert selected.name == "e4"

def test_base_priorities_calculated_correctly(standard_board, memory):
    """Test that base priorities govern the selection before tactical overrides apply."""
    strategy = ConflictPriorityStrategy(standard_board, memory)
    
    # In the opening, develop_minors (10 + 4 = 14) > control_center (8 + 4 = 12)
    e4_event = bp.BEvent("e4", {"scenario": "control_center"}) 
    Nf3_event = bp.BEvent("Nf3", {"scenario": "develop_minors"}) 
    
    statements = [
        {"request": [e4_event, Nf3_event]}
    ]
    
    # Disable alpha-beta search validation by keeping valid_events <= 1 (if we had 1)
    # But since we have 2, alpha-beta will run.
    # However, since it's move 1, alpha-beta beam search doesn't trigger! 
    # (The strategy checks `if len(valid_events) > 1 and self.board.fullmove_number > 2:`)
    # So this purely tests base priority.
    selected = strategy.select(statements)
    assert selected.name == "Nf3"

def test_alpha_beta_validation_overrides(memory):
    """Test that alpha-beta search can override a high-priority but tactically bad move."""
    # White to move, fullmove > 2 to trigger beam search.
    # White Queen on d1, White King on f1. Black King on e8, Black pawn on d7.
    # Qxd7+ loses the queen to Kxd7. Qd6 is a safe move.
    board = DualBoard("4k3/3p4/8/8/8/8/8/3Q1K2 w - - 0 10")
    strategy = ConflictPriorityStrategy(board, memory)
    
    # Give the blunder a very high priority base scenario
    blunder_event = bp.BEvent("Qxd7+", {"scenario": "intercept_passed_pawns"})
    
    # Give the safe move a lower priority base scenario
    safe_event = bp.BEvent("Qd6", {"scenario": "control_center"})
    
    statements = [
        {"request": [blunder_event, safe_event]}
    ]
    
    selected = strategy.select(statements)
    
    # The safe move should be chosen because alpha-beta evaluates the blunder as losing a Queen.
    assert selected.name == "Qd6"
    assert "Action: Queen moves from d1 to d6" in selected.data["scenario"]

def test_alpha_beta_validation_confirms(memory):
    """Test that alpha-beta confirms the highest priority move if it's indeed good."""
    board = DualBoard("7k/R7/6K1/8/8/8/8/8 w - - 0 10")
    strategy = ConflictPriorityStrategy(board, memory)
    
    # Mate move gets highest priority
    mate_event = bp.BEvent("Ra8#", {"scenario": "corner_enemy_king"})
    
    # Safe move gets lower priority
    safe_event = bp.BEvent("Ra6", {"scenario": "fallback_safe_move"})
    
    statements = [
        {"request": [mate_event, safe_event]}
    ]
    
    selected = strategy.select(statements)
    
    assert selected.name == "Ra8#"
    assert "Mate Sequence" in selected.data["scenario"]

def test_zugzwang_guardrail(memory):
    """Test that the strategy picks the least bad move when all valid moves are bad but not blocked."""
    # White to move, all legal moves are blocked, fallback logic should kick in.
    board = DualBoard("8/8/8/8/8/4k3/8/3KQ3 w - - 0 10")
    strategy = ConflictPriorityStrategy(board, memory)
    
    Qd2_event = bp.BEvent("Qd2+", {"scenario": "create_threats"})
    Qe2_event = bp.BEvent("Qe2+", {"scenario": "create_threats"})
    
    # Both are requested, but both are blocked
    statements = [
        {"request": [Qd2_event, Qe2_event]},
        {"block": [Qd2_event, Qe2_event], "semantic_reasons": {"Qd2+": "blocked", "Qe2+": "blocked"}}
    ]
    
    # Should fallback to a safe event or return None
    # Wait, if all requested events are blocked, valid_events is empty.
    # The guardrail logic kicks in and iterates over requested_events to find the least bad move!
    
    selected = strategy.select(statements)
    
    assert selected is not None
    assert selected.name in ["Qd2+", "Qe2+"]
    assert "graduated_guardrail" in selected.data["scenario"]
