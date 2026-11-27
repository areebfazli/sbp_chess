"""Tests for the paper's checkmate override, persistent plan state and Semantic Trace."""

import bppy as bp
import chess

from sbp_engine import llm_commentary
from sbp_engine.api import get_engine_move
from sbp_engine.core import DualBoard, EngineMemory
from sbp_engine.strategy import ConflictPriorityStrategy
from sbp_engine.threads.generators import maneuver_piece_to_outpost

TRACE_FIELDS = {"considered", "rejected_by", "selected", "requested_by", "confidence", "active_plan"}


# ---------------------------------------------------------------- checkmate override

def test_mating_move_wins_over_higher_priority_request():
    """A mate requested at the lowest priority still beats a priority-21 request."""
    # fullmove 1 keeps C++ rescoring off, so the ranking alone decides.
    board = DualBoard("7k/R7/6K1/8/8/8/8/8 w - - 0 1")
    strategy = ConflictPriorityStrategy(board, EngineMemory())
    mate = bp.BEvent("Ra8#", {"scenario": "fallback_safe_move (Safe move)"})
    other = bp.BEvent("Ra6", {"scenario": "evade_threats (Rescuing rook on a7)"})
    selected = strategy.select([{"request": [other, mate]}])
    assert selected.name == "Ra8#"
    assert strategy.confidence_score == 0.95


def test_mating_move_survives_cpp_rescoring():
    """With C++ rescoring on, the mate is still selected and annotated as a mate."""
    board = DualBoard("7k/R7/6K1/8/8/8/8/8 w - - 0 10")
    strategy = ConflictPriorityStrategy(board, EngineMemory())
    others = [bp.BEvent(san, {"scenario": "evade_threats (Rescuing rook on a7)"}) for san in ("Ra6", "Rb7", "Kf6")]
    mate = bp.BEvent("Ra8#", {"scenario": "maximize_piece_mobility (Mobility)"})
    selected = strategy.select([{"request": others + [mate]}])
    assert selected.name == "Ra8#"
    assert "Mate Sequence" in selected.data["scenario"]


def test_checkmate_override_does_not_unblock_moves():
    """The override ranks admissible events; a blocked mate stays blocked."""
    board = DualBoard("7k/R7/6K1/8/8/8/8/8 w - - 0 1")
    strategy = ConflictPriorityStrategy(board, EngineMemory())
    mate = bp.BEvent("Ra8#", {"scenario": "fallback_safe_move"})
    other = bp.BEvent("Ra6", {"scenario": "control_center"})
    selected = strategy.select([{"request": [other, mate]}, {"block": [mate], "semantic_reasons": {"Ra8#": "test"}}])
    assert selected.name == "Ra6"


def test_engine_plays_mate_in_one():
    board = DualBoard("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30")
    move, info = get_engine_move(board, EngineMemory())
    assert move == "Rd8#"
    assert info["trace"]["confidence"] == 0.95


# ---------------------------------------------------------------- plan persistence

def _maneuver_events(board, memory):
    memory.update_ply_state(board)
    gen = maneuver_piece_to_outpost(board, memory)
    try:
        sync = next(gen)
    except StopIteration:
        return []
    if not sync:
        return []
    return [e.data["scenario"] for e in sync["request"]]


def test_plan_is_continued_on_a_later_engine_move():
    board = DualBoard("4k3/8/8/8/8/5N2/8/4K3 w - - 0 1")
    memory = EngineMemory()
    first = _maneuver_events(board, memory)
    assert any("Initiating plan" in s for s in first)
    target = memory.plan_target_square
    assert memory.active_plan == "knight_outpost" and target is not None

    # The engine plays something else; the opponent replies.
    board.push_san("Kd2")
    board.push_san("Ke7")
    second = _maneuver_events(board, memory)
    assert f"maneuver_piece_to_outpost (Continuing plan: routing Knight to {chess.square_name(target)})" in second
    assert memory.plan_target_square == target

    # The knight reaches the target: the plan is complete and is cleared.
    board.push(chess.Move(chess.F3, target))
    board.push_san("Ke8")
    third = _maneuver_events(board, memory)
    assert not any("Continuing plan" in s for s in third)
    assert memory.plan_target_square != target or memory.active_plan is None


def test_plan_is_abandoned_when_the_knight_is_captured():
    board = DualBoard("4kr2/8/8/8/8/5N2/8/4K3 w - - 0 1")
    memory = EngineMemory()
    assert any("Initiating plan" in s for s in _maneuver_events(board, memory))
    board.push_san("Kd2")
    board.push_san("Rxf3")
    assert _maneuver_events(board, memory) == []
    assert memory.active_plan is None


def test_plan_does_not_leak_into_an_unrelated_position():
    memory = EngineMemory()
    board = DualBoard("4k3/8/8/8/8/5N2/8/4K3 w - - 0 1")
    _maneuver_events(board, memory)
    assert memory.active_plan == "knight_outpost"

    # Same memory, unrelated position (not a continuation of the previous game).
    memory.update_ply_state(DualBoard("4k3/8/8/8/8/2N5/8/4K3 w - - 0 1"))
    assert memory.active_plan is None

    # Same game but the other side to move is not a continuation either.
    _maneuver_events(board, memory)
    board.push_san("Kd2")
    memory.update_ply_state(board)
    assert memory.active_plan is None


def test_engine_continues_plan_in_a_real_game(monkeypatch):
    """Replaying a calibration game (game_logs_1400.md game 1, SBP White), a plan made by
    get_engine_move on one move is requested as "Continuing plan" on the next one."""
    import sbp_engine.api as api

    requests = []

    class Recording(ConflictPriorityStrategy):
        def select(self, statements, external_events=None):
            if not self.already_selected_first_event:
                requests.append([e.data.get("scenario", "") for t in statements if "request" in t
                                 for e in (t["request"] if isinstance(t["request"], list) else [t["request"]])])
            return super().select(statements, external_events)

    monkeypatch.setattr(api, "ConflictPriorityStrategy", Recording)
    moves = "e2e4 e7e6 f1b5 c7c5 b1c3 a7a6 b5c4 b7b5 c4f1".split()
    board = DualBoard()
    memory = EngineMemory()
    plans = []
    for uci in moves:
        if board.turn == chess.WHITE:
            _, info = get_engine_move(board, memory)
            plans.append(info["trace"]["active_plan"])
        board.push(chess.Move.from_uci(uci))
    # The last decision (ply 8, before Bf1) continues the d5 plan made on an earlier move.
    assert plans[-2] is not None and plans[-2]["target_square"] == "d5"
    assert "maneuver_piece_to_outpost (Continuing plan: routing Knight to d5)" in requests[-1]


# ---------------------------------------------------------------- Semantic Trace

def test_get_engine_move_returns_six_field_trace():
    # White queen on d4 is attacked by the c5 pawn: blocked/considered moves and a real confidence.
    board = DualBoard("r1bqkb1r/pppp1ppp/2n2n2/2p5/3Q4/2N5/PPP1PPPP/R1B1KBNR w KQkq - 0 6")
    memory = EngineMemory()
    move, info = get_engine_move(board, memory)
    trace = info["trace"]
    assert set(trace) == TRACE_FIELDS
    assert trace["selected"] == move
    assert trace["requested_by"] == info["scenario"].split()[0]
    assert trace["considered"] is not None and trace["rejected_by"] is not None
    assert 0.0 <= trace["confidence"] <= 1.0
    assert "scenario" in info  # existing return shape is kept


def test_trace_reports_plan_components():
    board = DualBoard("4k3/8/8/8/8/5N2/8/4K3 w - - 0 1")
    memory = EngineMemory()
    _, info = get_engine_move(board, memory)
    assert memory.active_plan == "knight_outpost"
    plan = info["trace"]["active_plan"]
    assert plan["plan"] == "knight_outpost"
    assert plan["target_square"] == chess.square_name(memory.plan_target_square)
    assert plan["route"] == [chess.square_name(s) for s in memory.plan_path]


def test_book_move_trace():
    move, info = get_engine_move(DualBoard(), EngineMemory())
    assert info["reason"] == "Opening Book"
    assert set(info["trace"]) == TRACE_FIELDS
    assert info["trace"]["selected"] == move


def test_commentator_passes_trace_to_explain_move(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_commentary, "explain_move", lambda san, trace: calls.append((san, trace)) or "ok")
    board = DualBoard("r1bqkb1r/pppp1ppp/2n2n2/2p5/3Q4/2N5/PPP1PPPP/R1B1KBNR w KQkq - 0 6")
    move, info = get_engine_move(board, EngineMemory())
    commentator = llm_commentary.LLMCommentator(enabled=True)
    commentator.add_move(0, board.fen(), move, info["trace"])
    commentator.stop()
    assert calls == [(move, info["trace"])]
    assert commentator.get_commentaries() == {0: "ok"}
