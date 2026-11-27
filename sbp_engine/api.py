import chess
from typing import Optional, Tuple
import bppy as bp

from sbp_engine.core import EngineMemory
from sbp_engine.strategy import TraceCaptureListener, ConflictPriorityStrategy
from sbp_engine.threads import blockers, calculators, generators
from sbp_engine.opening_book import get_book_move

def _plan_state(memory: EngineMemory) -> Optional[dict]:
    """The Engine-Memory plan components (identifier, target square, knight route), if a plan exists."""
    if memory.active_plan is None:
        return None
    return {
        "plan": memory.active_plan,
        "piece": chess.piece_name(memory.plan_piece_type) if memory.plan_piece_type else None,
        "target_square": chess.square_name(memory.plan_target_square) if memory.plan_target_square is not None else None,
        "route": [chess.square_name(sq) for sq in memory.plan_path],
    }

def get_engine_move(board: chess.Board, memory: EngineMemory) -> Tuple[str, dict]:
    """
    Select the engine's move.

    Returns the move (SAN) and an info dict: the selected event's data (e.g. "scenario"),
    or {"reason": "Opening Book"}, plus "trace", the six-field Semantic Trace record
    (considered, rejected_by, selected, requested_by, confidence, active_plan).
    """
    book_move = get_book_move(board)
    if isinstance(book_move, str):
        trace = {
            "considered": None,
            "rejected_by": None,
            "selected": book_move,
            "requested_by": "opening_book",
            "confidence": None,
            "active_plan": _plan_state(memory),
        }
        return book_move, {"reason": "Opening Book", "trace": trace}

    memory.update_ply_state(board)
    listener = TraceCaptureListener()
    strategy = ConflictPriorityStrategy(board, memory)
    
    bthreads = [
        blockers.prevent_blunders(board, memory),
        calculators.calculate_tactics(board, memory),
        calculators.evade_threats(board, memory),
        generators.defend_pieces(board, memory),

        calculators.pin_and_skewer_detection(board, memory),

        blockers.prevent_center_surrender(board, memory),

        generators.develop_minors(board, memory),
        generators.control_center(board, memory),
        generators.king_safety_castle(board, memory),

        blockers.repetition_tracking(board, memory),
        blockers.preserve_bishop_pair(board, memory),

        blockers.prevent_king_shield_weakness(board, memory),
        generators.control_open_files(board, memory),
        generators.maximize_piece_mobility(board, memory),
        generators.create_threats(board, memory),
        generators.defend_king_sector(board, memory),
        generators.attack_king_sector(board, memory),
        generators.gain_space(board, memory),

        generators.maneuver_piece_to_outpost(board, memory),
        generators.evict_opponent_outpost(board, memory),
        generators.recognize_minority_attack(board, memory),
        generators.simplify_when_ahead(board, memory),
        generators.rooks_to_seventh_rank(board, memory),
        blockers.prevent_stalemate(board, memory),

        generators.improve_pawn_structure(board, memory),
        generators.push_passed_pawns(board, memory),
        generators.blockade_passed_pawns(board, memory),
        generators.intercept_passed_pawns(board, memory),
        generators.endgame_king_activity(board, memory),
        generators.corner_enemy_king(board, memory),
        generators.prophylactic_defense(board, memory),
        generators.punish_bad_bishop(board, memory),

        generators.fallback_safe_move(board, memory)
    ]

    b_prog = bp.BProgram(bthreads=bthreads, event_selection_strategy=strategy, listener=listener)
    b_prog.run()
    
    event = listener.captured_event
    move_name = event.name if event else None
    data = event.data if event else {}
    scenario = data.get("scenario", "")
    trace = {
        "considered": strategy.considered_move,
        "rejected_by": strategy.rejected_by,
        "selected": move_name,
        # The thread the arbitrator ranks the move under (first word of its scenario label).
        "requested_by": scenario.split()[0] if scenario else None,
        "confidence": strategy.confidence_score,
        "active_plan": _plan_state(memory),
    }
    return move_name, {**data, "trace": trace}
