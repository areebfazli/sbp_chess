import chess
import bppy as bp
from typing import List, Optional, Any
from .core import (
    EngineConfig,
    PIECE_VALUES,
    KNIGHT_PST,
    BISHOP_PST,
    PAWN_PST,
    get_pawn_structure_score,
    get_unavoidable_threat,
    static_exchange_evaluation,
    EngineMemory
)

class ConflictPriorityStrategy(bp.SimpleEventSelectionStrategy):
    """
    A custom event selection strategy prioritizing chess moves based on scenarios and tactical evaluations.
    """
    # Added to a mating move's priority: larger than any phase-adjusted priority, so a
    # mating move always ranks first; mates keep their thread's ordering among themselves.
    CHECKMATE_OVERRIDE_BONUS = 1000
    def __init__(self, board: chess.Board, memory: EngineMemory) -> None:
        """
        Initialize the strategy.

        Args:
            board: The current chess board state.
            memory: The EngineMemory for caching and sharing state.
        """
        super().__init__()
        self.considered_move, self.rejected_by = None, None
        self.board = board # We pass the board in so the strategy can calculate material in desperation
        self.memory = memory
        
        self.priority_map = {
            "calculate_tactics": 15,
            "recognize_minority_attack": 14.5,
            "create_pin_skewer": 15.5,
            "evade_threats": 21,
            "defend_king_sector": 20.8,
            "defend_pieces": 20,
            "king_safety_castle_safe": 13,
            "king_safety_castle_risky": 11,
            "gain_space": 10.5,
            "develop_minors": 10,
            "create_threats": 9,
            "maneuver_piece_to_outpost": 9,
            "control_center": 8,
            "attack_king_sector": 8,
            "improve_pawn_structure": 7,
            "control_open_files": 6,
            "maximize_piece_mobility": 5,
            "punish_bad_bishop": 4.5,
            "intercept_passed_pawns": 22,
            "push_passed_pawns": 16,
            "endgame_king_activity": 12,
            "corner_enemy_king": 18,

            "simplify_when_ahead": 10,

            "fallback_safe_move": 1,
        }
        
        game_phase = "opening"
        if board.fullmove_number >= 12:
            game_phase = "midgame"
            
        queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(board.pieces(chess.QUEEN, chess.BLACK))
        total_pieces = chess.popcount(board.occupied)
        if total_pieces <= 14 or (queens == 0 and total_pieces <= 20):
            game_phase = "endgame"
            
        if game_phase == "opening":
            self.priority_map["control_center"] += 4
            self.priority_map["develop_minors"] += 4
            self.priority_map["king_safety_castle_safe"] += 3
            self.priority_map["king_safety_castle_risky"] += 3
        elif game_phase == "midgame":
            self.priority_map["rooks_to_seventh_rank"] = 11.5
            self.priority_map["prophylactic_defense"] = 9.5
            self.priority_map["attack_king_sector"] += 2
            self.priority_map["control_open_files"] += 2
            
            my_pieces_under_attack = any(
                board.is_attacked_by(not board.turn, sq)
                for sq in chess.SQUARES
                if board.color_at(sq) == board.turn
                and board.piece_type_at(sq) != chess.KING
                and static_exchange_evaluation(board, sq, not board.turn) > 0
            )
            if not my_pieces_under_attack:
                self.priority_map["gain_space"] += 4
                self.priority_map["control_open_files"] += 3
        elif game_phase == "endgame":
            self.priority_map["rooks_to_seventh_rank"] = 11.5
            self.priority_map["prophylactic_defense"] = 9.5
            self.priority_map["improve_pawn_structure"] += 5
            self.priority_map["intercept_passed_pawns"] += 5
            self.priority_map["push_passed_pawns"] += 5
            self.priority_map["corner_enemy_king"] += 5
            
        if not board.has_castling_rights(board.turn):
            self.priority_map["king_safety_castle_safe"] = 0
            self.priority_map["king_safety_castle_risky"] = 0
        self.confidence_score = 1.0
        self.already_selected_first_event = False

    def select(self, statements: List[Any], external_events: Optional[List[Any]] = None) -> Any:
        """
        Select the highest priority event (move) among the requested and unblocked events.

        Args:
            statements: List of statement dictionaries from b-threads.
            external_events: Optional list of external events.

        Returns:
            The selected event (move) or None.
        """
        if self.already_selected_first_event:
            return None
            
        requested_events, blocked_events_info = [], []

        for ticket in statements:
            if 'request' in ticket:
                reqs = ticket['request'] if isinstance(ticket['request'], list) else [ticket['request']]
                requested_events.extend(reqs)
                
        for ticket in statements:
            if 'block' in ticket:
                block_set = ticket['block']
                semantic_reasons = ticket.get('semantic_reasons', {}) 
                for req_event in requested_events:
                    if req_event in block_set:
                        reason = semantic_reasons.get(req_event.name, ticket.get('scenario', 'unknown_blocker'))
                        blocked_events_info.append((req_event, reason))
        
        if self.considered_move is None and blocked_events_info:
            for b_event, blocker_reason in blocked_events_info:
                self.considered_move = b_event.name
                self.rejected_by = blocker_reason 
        
        blocked_names = [e[0].name for e in blocked_events_info]
        
        valid_events = [e for e in requested_events if e.name not in blocked_names]

        # Checkmate override: an admissible move that delivers mate, whichever
        # B-thread requested it, is decided from the board rather than from a label.
        mating_names = set()
        for e in valid_events:
            try:
                move = self.board.parse_san(e.name)
            except ValueError:
                continue
            if self.board.gives_check(move):
                self.board.push(move)
                try:
                    if self.board.is_checkmate():
                        mating_names.add(e.name)
                finally:
                    self.board.pop()

        def event_sort_key(e):
            scenario = e.data.get("scenario", "unknown")
            base_scenario = scenario.split()[0]
            base_score = self.priority_map.get(base_scenario, 0)
            
            if "Defend" in scenario:
                base_score += 0.3
            elif "Form Chain/Duo" in scenario:
                base_score += 1.5
                
            if base_scenario == "simplify_when_ahead":
                my_mat = sum(len(self.board.pieces(pt, self.board.turn)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
                en_mat = sum(len(self.board.pieces(pt, not self.board.turn)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
                adv = my_mat - en_mat
                if adv > 2:
                    base_score += min(adv, 10) * 0.5
            
            priority = base_score
            
            if e.name in mating_names:
                priority += self.CHECKMATE_OVERRIDE_BONUS
                
            try:
                move = self.board.parse_san(e.name)
            except ValueError:
                return (-9999, -9999, -9999)
            if (move.to_square, move.from_square) in self.memory.move_history:
                priority -= 5.0
                
            if (self.board._transposition_key(), e.name) not in self.memory.eval_cache:
                material_gain = 0
                if self.board.is_capture(move):
                    if self.board.is_en_passant(move):
                        material_gain += PIECE_VALUES[chess.PAWN]
                    else:
                        captured = self.board.piece_type_at(move.to_square)
                        if captured:
                            material_gain += PIECE_VALUES[captured]
                if move.promotion:
                    material_gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
                        
                moving_piece = self.board.piece_type_at(move.from_square)
                my_color = self.board.turn
                try:
                    self.board.push(move)
                    threat_after = get_unavoidable_threat(self.board, not self.board.turn, self.memory)
                    pawn_struct_after = get_pawn_structure_score(self.board, my_color)
                finally:
                    self.board.pop()
                
                net_tactical = material_gain - threat_after
                
                pst = 0
                if moving_piece and moving_piece not in [chess.KING, chess.ROOK, chess.QUEEN]:
                    sq = move.to_square
                    if my_color == chess.BLACK:
                        sq = chess.square_mirror(sq)
                    PST_MAP = {
                        chess.KNIGHT: KNIGHT_PST,
                        chess.BISHOP: BISHOP_PST,
                        chess.PAWN: PAWN_PST,
                    }
                    pst = PST_MAP[moving_piece][sq]
                
                self.memory.eval_cache[(self.board._transposition_key(), e.name)] = (net_tactical, pst + pawn_struct_after)
            
            net_tactical, eval_score = self.memory.eval_cache[(self.board._transposition_key(), e.name)]
            return (priority, net_tactical, eval_score)

        if not valid_events: 
            least_bad_move = None
            best_tactical_net = -float('inf')
            
            for req_event in requested_events:
                try:
                    move = self.board.parse_san(req_event.name)
                except ValueError:
                    continue
                
                is_capture = self.board.is_capture(move)
                material_gain = 0
                if is_capture:
                    if self.board.is_en_passant(move):
                        material_gain += PIECE_VALUES[chess.PAWN]
                    else:
                        captured = self.board.piece_type_at(move.to_square)
                        if captured:
                            material_gain += PIECE_VALUES[captured]
                if move.promotion:
                    material_gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]

                my_color = self.board.turn
                self.board.push(move)
                try:
                
                    allows_mate = False
                    for enemy_reply in self.board.legal_moves:
                        self.board.push(enemy_reply)
                        try:
                            if self.board.is_checkmate():
                                allows_mate = True
                        finally:
                            self.board.pop()
                        if allows_mate: break
                    
                    if allows_mate:
                        continue
                    
                    max_enemy_gain = 0
                    for enemy_reply in self.board.legal_moves:
                        enemy_capture_gain = 0
                        if self.board.is_capture(enemy_reply) and not self.board.is_en_passant(enemy_reply):
                            enemy_capture_gain = static_exchange_evaluation(self.board, enemy_reply.to_square, not my_color)
                        
                        self.board.push(enemy_reply)
                        try:
                            static_threat = get_unavoidable_threat(self.board, my_color, self.memory)
                        
                            king_breach = False
                            king_sq = self.board.king(my_color)
                            if king_sq is not None:
                                for sq in chess.SQUARES:
                                    if sq != king_sq and chess.square_distance(sq, king_sq) <= 2:
                                        piece_on_sq = self.board.piece_type_at(sq)
                                        if piece_on_sq and self.board.color_at(sq) == my_color:
                                            if self.board.is_attacked_by(not my_color, sq):
                                                attackers_list = self.board.attackers(not my_color, sq)
                                                defenders_list = self.board.attackers(my_color, sq)
                                                has_queen = any(self.board.piece_type_at(a) == chess.QUEEN for a in attackers_list)
                                                if len(attackers_list) > len(defenders_list) and (len(attackers_list) >= 2 or has_queen):
                                                    king_breach = True
                                                    break
                        finally:
                            self.board.pop()
                    
                        total_enemy_gain = enemy_capture_gain + static_threat
                        if king_breach:
                            total_enemy_gain += 100
                        
                        if total_enemy_gain > max_enemy_gain:
                            max_enemy_gain = total_enemy_gain
                        
                    net_tactical = material_gain - max_enemy_gain
                
                    if net_tactical > best_tactical_net:
                        best_tactical_net = net_tactical
                        least_bad_move = req_event
                    
                finally:
                    self.board.pop()
                
            if least_bad_move:
                self.considered_move = least_bad_move.name
                self.rejected_by = "Graduated Guardrail (Zugzwang detected. Forced to sacrifice material, but picking the mathematically least damaging move to stay alive.)"
                
                least_bad_move.data["scenario"] = "graduated_guardrail (Forced material sacrifice to survive)"
                self.confidence_score = 0.1
                self.already_selected_first_event = True
                return least_bad_move
                
            self.confidence_score = 0.0
            self.already_selected_first_event = True
            return requested_events[0] if requested_events else None
            
        valid_events.sort(key=event_sort_key, reverse=True)
        
        selected = valid_events[0]
        
        cpp_engine = getattr(self.board, 'cpp_engine', None)
        
        if len(valid_events) > 1 and self.board.fullmove_number > 2 and cpp_engine is not None:
            # Pass up to 20 candidates instead of 5. C++ search is extremely fast, 
            # and restricting it to 5 caused fatal blindspots where it was forced to choose
            # between 5 equally bad priority-20 blunders while good priority-15 moves were hidden.
            top_candidates = valid_events[:20]
            if selected.name in mating_names:
                # Checkmate override: C++ rescoring may only choose among mating moves.
                top_candidates = [e for e in top_candidates if e.name in mating_names]

            sorted_candidates = []
            for candidate in top_candidates:
                try:
                    move = self.board.parse_san(candidate.name)
                    base_priority = event_sort_key(candidate)[0]
                    sorted_candidates.append((move.uci(), float(base_priority)))
                except ValueError:
                    continue
                    
            if sorted_candidates:
                search_depth = EngineConfig.ENDGAME_SEARCH_DEPTH if chess.popcount(self.board.occupied) <= 10 else EngineConfig.SEARCH_DEPTH
                score, best_uci = cpp_engine.search_semantic(search_depth, sorted_candidates)
                
                best_candidate = selected
                for candidate in top_candidates:
                    try:
                        if self.board.parse_san(candidate.name).uci() == best_uci:
                            best_candidate = candidate
                            break
                    except ValueError:
                        pass
                try:
                    move = self.board.parse_uci(best_uci)
                    piece = self.board.piece_type_at(move.from_square)
                    p_name = chess.piece_name(piece).capitalize() if piece else "Piece"
                    from_sq = chess.square_name(move.from_square)
                    to_sq = chess.square_name(move.to_square)
                    
                    action_desc = f"{p_name} moves from {from_sq} to {to_sq}"
                    
                    if self.board.is_capture(move):
                        if self.board.is_en_passant(move):
                            action_desc += " capturing pawn en passant"
                        else:
                            captured = self.board.piece_type_at(move.to_square)
                            if captured:
                                action_desc += f" capturing {chess.piece_name(captured)}"
                    
                    if move.promotion:
                        action_desc += f" promoting to {chess.piece_name(move.promotion)}"
                        
                    if self.board.gives_check(move):
                        action_desc += " with check"
                    
                    best_priority = event_sort_key(best_candidate)[0]
                    cpp_cp = int(score - best_priority)
                    
                    if abs(cpp_cp) > 90000:
                        eval_str = "Mate Sequence" if cpp_cp > 0 else "Forced Mate (Negative)"
                    else:
                        eval_str = f"{cpp_cp / 100.0:+.2f} pawns"
                        
                    tactical_details = f"Action: {action_desc}. Evaluation: {eval_str}."
                except Exception:
                    tactical_details = f"Evaluation: {int(score) / 100.0:+.2f} pawns."
                
                scenario_text = best_candidate.data.get('scenario', '')
                if "fallback_safe_move" in scenario_text:
                    scenario_text = "pure_tactics (Calculated tactical combination)"
                    
                best_candidate.data["scenario"] = f"{scenario_text}. {tactical_details}"
                selected = best_candidate
    
        best_stats = event_sort_key(selected)
        priority = best_stats[0]
        net_tactical = best_stats[1]
        
        if priority >= 7 or net_tactical > 0:
            self.confidence_score = 0.95
        elif priority >= 3:
            self.confidence_score = 0.65
        else:
            self.confidence_score = 0.35
            
        self.already_selected_first_event = True
        return selected

class TraceCaptureListener(bp.BProgramRunnerListener):
    """Listener to capture the first selected event in the B-program execution."""
    def __init__(self) -> None:
        """Initialize the listener with an empty captured event."""
        self.captured_event: Any = None
    def event_selected(self, b_program: Any, event: Any) -> None: 
        """Record the first selected event."""
        if self.captured_event is None: self.captured_event = event
    def starting(self, b_program: Any) -> None: pass
    def started(self, b_program: Any) -> None: pass
    def super_step_done(self, b_program: Any) -> None: pass
    def ended(self, b_program: Any) -> None: pass
    def halted(self, b_program: Any) -> None: pass
    def b_thread_added(self, b_program: Any, b_thread: Any) -> None: pass
    def b_thread_removed(self, b_program: Any, b_thread: Any) -> None: pass
    def b_thread_done(self, b_program: Any, b_thread: Any) -> None: pass
    def assertion_failed(self, b_program: Any, exception: Any) -> None: pass
