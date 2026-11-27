import chess
import bppy as bp
from ..core import (
    PIECE_VALUES,
    static_exchange_evaluation
)



@bp.thread
def evade_threats(board, memory):
    requests = []
    my_color = board.turn
    enemy_color = not board.turn
    for sq in chess.SQUARES:
        piece = board.piece_type_at(sq)
        if piece and board.color_at(sq) == my_color and piece != chess.KING:
            if board.is_attacked_by(enemy_color, sq):
                if static_exchange_evaluation(board, sq, enemy_color, memory) > 0:
                    for move in memory.cached_legal_moves:
                        if move.from_square == sq:
                            san_move = board.san(move)
                            board.push(move)
                            try:
                                if static_exchange_evaluation(board, move.to_square, enemy_color, memory) <= 0:
                                    p_name = chess.piece_name(piece)
                                    sq_name = chess.square_name(sq)
                                    requests.append(bp.BEvent(san_move, {"scenario": f"evade_threats (Rescuing {p_name} on {sq_name})"}))
                            finally:
                                board.pop()
    if requests: yield bp.sync(request=requests)



@bp.thread
def calculate_tactics(board, memory):
    requests = []
    my_color = board.turn
    enemy_color = not my_color
    
    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        is_check = board.gives_check(move)
        is_capture = board.is_capture(move)
        
        # 1. Search for forcing tactical sequences
        if is_check or is_capture:
            base_eval = board.cpp_engine.evaluate(bool(my_color))
            board.push(move)
            try:
                score = board.cpp_engine.quiescence(-10000.0, 10000.0, False, bool(my_color))
                gain = score - base_eval
            finally:
                board.pop()
            
            if gain > 20.0:  # 20.0 is roughly 2 pawns advantage
                memory.sound_sacrifices.add(san_move)
                explanation = f"calculate_tactics (Forcing Sequence: {san_move} winning ~{int(gain/10)} material)"
                requests.append(bp.BEvent(san_move, {"scenario": explanation}))
                continue
                
        # 2. Check for simple 1-ply tactical threats and discovered attacks
        enemy_squares_before = chess.SquareSet(board.occupied_co[enemy_color])
        attacked_before = {sq for sq in enemy_squares_before if board.attackers(my_color, sq)}
        
        board.push(move)
        try:
            targets_attacked_by_moved = board.attacks(move.to_square)
            valuable_targets = 0
            moving_piece = board.piece_type_at(move.to_square)
            
            enemy_squares_now = chess.SquareSet(board.occupied_co[enemy_color])
            for t in enemy_squares_now:
                target_piece = board.piece_type_at(t)
                is_direct_attack = (t in targets_attacked_by_moved)
                is_new_attack = (t not in attacked_before)
                
                if is_direct_attack:
                    if PIECE_VALUES[target_piece] > PIECE_VALUES[moving_piece] or not board.attackers(enemy_color, t):
                        valuable_targets += 1
                        continue
                        
                if is_new_attack and board.is_attacked_by(my_color, t):
                    my_attackers = board.attackers(my_color, t).difference({move.to_square})
                    if my_attackers:
                        min_attacker_val = min(PIECE_VALUES[board.piece_type_at(a)] for a in my_attackers)
                        if PIECE_VALUES[target_piece] > min_attacker_val or not board.attackers(enemy_color, t):
                            valuable_targets += 1
                            
            if valuable_targets >= 2:
                requests.append(bp.BEvent(san_move, {"scenario": f"calculate_tactics (Fork/Discovered attack creating {valuable_targets} threats)"}))
        finally:
            board.pop()
        
    if requests:
        yield bp.sync(request=requests)




@bp.thread
def pin_and_skewer_detection(board, memory):
    requests = []
    my_color = board.turn
    enemy_color = not my_color
    
    def get_tactical_pins_skewers():
        found = 0
        sliders = (board.pieces(chess.BISHOP, my_color) | 
                   board.pieces(chess.ROOK, my_color) | 
                   board.pieces(chess.QUEEN, my_color))
        for sq in chess.SquareSet(sliders):
            attacks = board.attacks(sq) & board.occupied_co[enemy_color]
            for e_sq in chess.SquareSet(attacks):
                target_p_type = board.piece_type_at(e_sq)
                ray_occupants = chess.BB_RAYS[sq][e_sq] & board.occupied
                behind_occupants = [b for b in chess.SquareSet(ray_occupants) 
                                    if chess.square_distance(sq, b) > chess.square_distance(sq, e_sq)]
                if behind_occupants:
                    first_behind = min(behind_occupants, key=lambda b: chess.square_distance(sq, b))
                    if board.color_at(first_behind) == enemy_color:
                        behind_p_type = board.piece_type_at(first_behind)
                        t_val = PIECE_VALUES[target_p_type]
                        b_val = PIECE_VALUES[behind_p_type]
                        if (t_val >= 3 and b_val <= t_val) or (t_val > 0 and b_val >= t_val):
                            if b_val >= 3 or t_val >= 3:
                                found += 1
        return found

    pre_count = get_tactical_pins_skewers()
    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        board.push(move)
        try:
            post_count = get_tactical_pins_skewers()
        finally:
            board.pop()
        if post_count > pre_count:
            p_name = chess.piece_name(board.piece_type_at(move.from_square))
            requests.append(bp.BEvent(san_move, {"scenario": f"create_pin_skewer (Using {p_name} to pin/skewer enemy pieces)"}))
            
    if requests: yield bp.sync(request=requests)



