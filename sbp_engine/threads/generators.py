import chess
import bppy as bp
from ..core import (
    PIECE_VALUES,
    CENTER_SCORE,
    KNIGHT_PST,
    BISHOP_PST,
    PAWN_PST,
    get_pawn_structure_score,
    get_king_sector,
    is_passed_pawn,
    is_king_in_rule_of_square,
    plan_knight_route
)


@bp.thread
def king_safety_castle(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    for move in memory.cached_legal_moves:
        if board.is_castling(move):
            to_file = chess.square_file(move.to_square)
            is_kingside = (to_file >= 6)
            files_to_check = [5, 6, 7] if is_kingside else [0, 1, 2]
            enemy_attacks = 0
            for r in range(8):
                for f in files_to_check:
                    sq = chess.square(f, r)
                    if board.is_attacked_by(enemy_color, sq):
                        enemy_attacks += 1
            if enemy_attacks < 3:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "king_safety_castle_safe"}))
            else:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "king_safety_castle_risky"}))
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def control_center(board, memory):
    center_squares = [chess.E4, chess.D4, chess.E5, chess.D5]
    requests_list = []
    for move in memory.cached_legal_moves:
        if board.piece_type_at(move.from_square) == chess.PAWN and move.to_square in center_squares:
            p_name = chess.piece_name(board.piece_type_at(move.from_square))
            requests_list.append(bp.BEvent(board.san(move), {"scenario": f"control_center (Contesting central square {chess.square_name(move.to_square)} with {p_name})" }))
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def develop_minors(board, memory):
    RIM_FILES = {0, 7}
    requests_list = []
    back_rank = chess.BB_RANK_1 if board.turn == chess.WHITE else chess.BB_RANK_8
    for move in memory.cached_legal_moves:
        piece = board.piece_type_at(move.from_square)
        if piece in [chess.KNIGHT, chess.BISHOP] and (chess.BB_SQUARES[move.from_square] & back_rank):
            if piece == chess.KNIGHT and chess.square_file(move.to_square) in RIM_FILES:
                continue
            requests_list.append(bp.BEvent(board.san(move), {"scenario": f"develop_minors (Developing {chess.piece_name(piece)} to {chess.square_name(move.to_square)})"}))
    if requests_list: yield bp.sync(request=requests_list)


@bp.thread
def defend_pieces(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    
    under_attack = []
    for sq in chess.SQUARES:
        piece = board.piece_type_at(sq)
        if piece and board.color_at(sq) == my_color:
            if board.is_attacked_by(enemy_color, sq):
                attackers = len(board.attackers(enemy_color, sq))
                defenders = len(board.attackers(my_color, sq))
                if attackers > defenders:
                    under_attack.append((sq, attackers, defenders, piece))
                    
    if not under_attack: return

    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        board.push(move)
        try:
            for sq, attackers, defenders, piece in under_attack:
                if move.from_square == sq:
                    if not board.is_attacked_by(enemy_color, move.to_square):
                        p_name = chess.piece_name(piece)
                        requests_list.append(bp.BEvent(san_move, {"scenario": f"defend_pieces (Evading with {p_name} on {chess.square_name(sq)})"}))
                else:
                    new_defenders = len(board.attackers(my_color, sq))
                    new_attackers = len(board.attackers(enemy_color, sq))
                    if new_defenders > defenders or new_attackers < attackers:
                        p_name = chess.piece_name(piece)
                        requests_list.append(bp.BEvent(san_move, {"scenario": f"defend_pieces (Defending {p_name} on {chess.square_name(sq)})"}))
        finally:
            board.pop()
                            
    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def create_threats(board, memory):
    requests_list = []
    enemy_color = not board.turn
    
    for move in memory.cached_legal_moves:
        if board.is_capture(move):
            continue
            
        mover = board.piece_type_at(move.from_square)
        if not mover:
            continue
        mover_val = PIECE_VALUES[mover]
        
        san_move = board.san(move)
        already_attacked = board.attacks(move.from_square)
        board.push(move)
        try:
        
            attacks = board.attacks(move.to_square)
            creates_good_threat = False
            threat_msg = "create_threats (1-ply Attack)"
        
            for sq in attacks:
                if sq in already_attacked:
                    continue
                target = board.piece_type_at(sq)
                if target and board.color_at(sq) == enemy_color:
                    target_val = PIECE_VALUES[target]
                    enemy_defenders = len(board.attackers(enemy_color, sq))
                
                    if enemy_defenders == 0 or target_val > mover_val:
                        creates_good_threat = True
                        threat_msg = f"create_threats (Attacking {chess.piece_name(target)} on {chess.square_name(sq)})"
                        break
        
        finally:
            board.pop()
        
        if creates_good_threat:
            requests_list.append(bp.BEvent(san_move, {"scenario": threat_msg}))
            continue
            
    if requests_list:
        yield bp.sync(request=requests_list)


@bp.thread
def attack_king_sector(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    enemy_king_sector = get_king_sector(board, enemy_color)
    
    current_attacks = 0
    for sq in enemy_king_sector:
        current_attacks += len(board.attackers(my_color, sq))
        
    for move in memory.cached_legal_moves:
        p = board.piece_type_at(move.from_square)
        if p and p == chess.KING:
            continue
            
        board.push(move)
        try:
            new_attacks = 0
            for sq in enemy_king_sector:
                new_attacks += len(board.attackers(my_color, sq))
        finally:
            board.pop()
        
        if new_attacks > current_attacks:
            requests_list.append(bp.BEvent(board.san(move), {"scenario": f"attack_king_sector (Increasing pressure: {chess.piece_name(p)} targets king zone)"}))
            
    my_king = board.king(my_color)
    en_king = board.king(enemy_color)
    if my_king is not None and en_king is not None:
        my_kf = chess.square_file(my_king)
        en_kf = chess.square_file(en_king)
        opposite_castled = False
        if (my_kf >= 5 and en_kf <= 2) or (my_kf <= 2 and en_kf >= 5):
            opposite_castled = True
            
        if opposite_castled:
            storm_files = [0, 1, 2] if en_kf <= 2 else [5, 6, 7]
            for move in memory.cached_legal_moves:
                p = board.piece_type_at(move.from_square)
                if p and p == chess.PAWN:
                    if chess.square_file(move.from_square) in storm_files:
                        requests_list.append(bp.BEvent(board.san(move), {"scenario": "attack_king_sector (Launch Pawn Storm)"}))

    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def defend_king_sector(board, memory):
    my_color = board.turn
    enemy_color = not my_color
    my_king_sector = get_king_sector(board, my_color)
    
    current_enemy_attacks = 0
    for sq in my_king_sector:
        current_enemy_attacks += len(board.attackers(enemy_color, sq))
        
    if current_enemy_attacks >= 2:
        requests_list = []
        for move in memory.cached_legal_moves:
            san_move = board.san(move)
            board.push(move)
            try:
                new_king_sector = get_king_sector(board, my_color)
                new_enemy_attacks = 0
                for sq in new_king_sector:
                    new_enemy_attacks += len(board.attackers(enemy_color, sq))
                    
                if new_enemy_attacks < current_enemy_attacks:
                    king_sq = chess.square_name(board.king(my_color))
                    requests_list.append(bp.BEvent(san_move, {"scenario": f"defend_king_sector (Reducing enemy pressure on king at {king_sq})"}))
            finally:
                board.pop()
                
        if requests_list:
            yield bp.sync(request=requests_list)

@bp.thread
def improve_pawn_structure(board, memory):
    requests_list = []
    my_color = board.turn
    for move in memory.cached_legal_moves:
        p = board.piece_type_at(move.from_square)
        if p and p == chess.PAWN:
            san = board.san(move)
            board.push(move)
            try:
                sq = move.to_square
                rank = chess.square_rank(sq)
                file = chess.square_file(sq)
                duo = False
                for df in [-1, 1]:
                    if 0 <= file + df <= 7:
                        adj = board.piece_type_at(chess.square(file + df, rank))
                        if adj and adj == chess.PAWN and board.color_at(chess.square(file + df, rank)) == my_color:
                            duo = True
                chain = False
                defenders = board.attackers(my_color, sq)
                for d in defenders:
                    dp = board.piece_type_at(d)
                    if dp and dp == chess.PAWN:
                        chain = True
            finally:
                board.pop()
            
            if chain or duo:
                requests_list.append(bp.BEvent(san, {"scenario": "improve_pawn_structure (Form Chain/Duo)"}))
            else:
                requests_list.append(bp.BEvent(san, {"scenario": "improve_pawn_structure"}))
    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def control_open_files(board, memory):
    requests_list = []
    open_files = []
    semi_open_files = []
    for file_idx in range(8):
        has_enemy_pawn = False
        has_my_pawn = False
        for rank_idx in range(8):
            sq = chess.square(file_idx, rank_idx)
            p = board.piece_type_at(sq)
            if p and p == chess.PAWN:
                if board.color_at(sq) == board.turn:
                    has_my_pawn = True
                else:
                    has_enemy_pawn = True
        if not has_my_pawn and not has_enemy_pawn:
            open_files.append(file_idx)
        elif not has_my_pawn and has_enemy_pawn:
            semi_open_files.append(file_idx)
            
    for move in memory.cached_legal_moves:
        p = board.piece_type_at(move.from_square)
        if p and p in [chess.ROOK, chess.QUEEN]:
            file_to = chess.square_file(move.to_square)
            file_letter = chess.FILE_NAMES[file_to]
            if file_to in open_files:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": f"control_open_files (Rook on fully open {file_letter}-file)"}))
            elif file_to in semi_open_files:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": f"control_open_files (Rook on semi-open {file_letter}-file)"}))
    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def recognize_minority_attack(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    
    my_pawns = board.pieces(chess.PAWN, my_color)
    en_pawns = board.pieces(chess.PAWN, enemy_color)
    qs_mask = chess.BB_FILE_A | chess.BB_FILE_B | chess.BB_FILE_C
    ks_mask = chess.BB_FILE_F | chess.BB_FILE_G | chess.BB_FILE_H
    
    my_qs = len(my_pawns & qs_mask)
    en_qs = len(en_pawns & qs_mask)
    
    my_ks = len(my_pawns & ks_mask)
    en_ks = len(en_pawns & ks_mask)
    
    qs_minority = my_qs < en_qs
    ks_minority = my_ks < en_ks
    
    for move in memory.cached_legal_moves:
        p = board.piece_type_at(move.from_square)
        if p and p == chess.PAWN:
            file_idx = chess.square_file(move.from_square)
            if (file_idx <= 2 and qs_minority) or (file_idx >= 5 and ks_minority):
                san_move = board.san(move)
                board.push(move)
                try:
                    is_break = False
                    for a_sq in board.attacks(move.to_square):
                        target = board.piece_type_at(a_sq)
                        if target and target == chess.PAWN and board.color_at(a_sq) == enemy_color:
                            is_break = True
                            break
                finally:
                    board.pop()
                if is_break:
                    flank = "queenside" if file_idx <= 2 else "kingside"
                    requests_list.append(bp.BEvent(san_move, {"scenario": f"recognize_minority_attack (Advancing {chess.FILE_NAMES[file_idx]}-pawn to create {flank} passed pawn)"}))

    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def simplify_when_ahead(board, memory):
    my_color = board.turn
    enemy_color = not my_color
    my_mat = sum(len(board.pieces(pt, my_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    en_mat = sum(len(board.pieces(pt, enemy_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    
    if my_mat > en_mat + 2:
        requests = []
        for move in memory.cached_legal_moves:
            if board.is_capture(move) and not board.is_en_passant(move):
                target_pt = board.piece_type_at(move.to_square)
                mover_pt = board.piece_type_at(move.from_square)
                if target_pt and mover_pt and target_pt != chess.PAWN:
                    if PIECE_VALUES[target_pt] == PIECE_VALUES[mover_pt]:
                        requests.append(bp.BEvent(board.san(move), {"scenario": "simplify_when_ahead (Trading pieces to convert material advantage)"}))
        if requests: yield bp.sync(request=requests)


@bp.thread
def maximize_piece_mobility(board, memory):
    requests_list = []
    for move in memory.cached_legal_moves:
        pt = board.piece_type_at(move.from_square)
        if pt == chess.KNIGHT:
            center_dist = abs(chess.square_file(move.to_square) - 3.5) + abs(chess.square_rank(move.to_square) - 3.5)
            if center_dist < 3:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "maximize_piece_mobility (Knight)"}))
        elif pt == chess.BISHOP:
            board.push(move)
            try:
                attacks = len(board.attacks(move.to_square))
            finally:
                board.pop()
            if attacks >= 7:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "maximize_piece_mobility (Bishop on open diagonal)"}))
    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def endgame_king_activity(board, memory):
    num_pieces = chess.popcount(board.occupied)
    if num_pieces > 10:
        return
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    king_sq = board.king(my_color)
    enemy_king_sq = board.king(enemy_color)
    if not king_sq or not enemy_king_sq: return
    
    center_squares = [chess.D4, chess.D5, chess.E4, chess.E5]
    
    for move in memory.cached_legal_moves:
        if board.piece_type_at(move.from_square) == chess.KING:
            san_move = board.san(move)
            center_dist = abs(chess.square_file(move.to_square) - 3.5) + abs(chess.square_rank(move.to_square) - 3.5)
            old_center_dist = abs(chess.square_file(move.from_square) - 3.5) + abs(chess.square_rank(move.from_square) - 3.5)
            
            rank_dist = abs(chess.square_rank(move.to_square) - chess.square_rank(enemy_king_sq))
            file_dist = abs(chess.square_file(move.to_square) - chess.square_file(enemy_king_sq))
            
            if center_dist < old_center_dist:
                requests_list.append(bp.BEvent(san_move, {"scenario": "endgame_king_activity (Centralize King)"}))
            if (rank_dist == 2 and file_dist == 0) or (file_dist == 2 and rank_dist == 0) or (rank_dist == 2 and file_dist == 2):
                requests_list.append(bp.BEvent(san_move, {"scenario": "endgame_king_activity (Take Opposition)"}))
                
            if num_pieces <= 6:
                old_dist = min(chess.square_distance(move.from_square, c) for c in center_squares)
                new_dist = min(chess.square_distance(move.to_square, c) for c in center_squares)
                if new_dist < old_dist:
                    requests_list.append(bp.BEvent(san_move, {"scenario": "endgame_king_activity (Move King to center)"}))
                
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def gain_space(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    for move in memory.cached_legal_moves:
        if board.piece_type_at(move.from_square) == chess.PAWN:
            to_rank = chess.square_rank(move.to_square)
            if (my_color == chess.WHITE and to_rank >= 4) or (my_color == chess.BLACK and to_rank <= 3):
                board.push(move)
                try:
                    safe = True
                    if board.is_attacked_by(enemy_color, move.to_square):
                        if len(board.attackers(enemy_color, move.to_square)) > len(board.attackers(my_color, move.to_square)):
                            safe = False
                finally:
                    board.pop()
                if safe:
                    requests_list.append(bp.BEvent(board.san(move), {"scenario": "gain_space"}))
    if requests_list: yield bp.sync(request=requests_list)



@bp.thread
def fallback_safe_move(board, memory):
    my_color = board.turn
    scored_moves = []
    last_my_move = board.move_stack[-2] if len(board.move_stack) >= 2 else None
    
    base_my_mat = sum(len(board.pieces(pt, my_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    base_en_mat = sum(len(board.pieces(pt, not my_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    
    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        pt = board.piece_type_at(move.from_square)
        from_rank = chess.square_rank(move.from_square)
        to_rank = chess.square_rank(move.to_square)
        is_backward = (to_rank < from_rank) if my_color == chess.WHITE else (to_rank > from_rank)
        
        my_mat = base_my_mat
        en_mat = base_en_mat
        
        if board.is_capture(move):
            if board.is_en_passant(move):
                en_mat -= PIECE_VALUES[chess.PAWN]
            else:
                captured_pt = board.piece_type_at(move.to_square)
                if captured_pt:
                    en_mat -= PIECE_VALUES[captured_pt]
        if move.promotion:
            my_mat += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
            
        mat_score = my_mat - en_mat
        
        board.push(move)
        try:
        
            pst = 0
            if pt and pt not in [chess.KING, chess.ROOK]:
                sq = move.to_square
                if my_color == chess.BLACK:
                    sq = chess.square_mirror(sq)
                PST_MAP = {
                    chess.KNIGHT: KNIGHT_PST,
                    chess.BISHOP: BISHOP_PST,
                    chess.PAWN: PAWN_PST,
                }
                table = PST_MAP.get(pt, CENTER_SCORE)
                pst = table[sq]
            
            repeat_penalty = 0
            if last_my_move and move.from_square == last_my_move.to_square:
                if move.to_square == last_my_move.from_square:
                    repeat_penalty = -10
                else:
                    repeat_penalty = -5
            
            retreat_penalty = 0
            if is_backward and pt in [chess.KNIGHT, chess.BISHOP, chess.QUEEN]:
                retreat_penalty = -2
            
            pawn_struct_after = get_pawn_structure_score(board, my_color)
            if board.is_stalemate():
                if my_mat < en_mat - 3:
                    pawn_struct_after += 1000
                elif my_mat > en_mat + 3:
                    pawn_struct_after -= 1000
        finally:
            board.pop()
        
        total_score = mat_score * 10 + pst + repeat_penalty + retreat_penalty + pawn_struct_after
        scored_moves.append((san_move, total_score))
        
    scored_moves.sort(key=lambda x: x[1], reverse=True)
    requests_list = [bp.BEvent(m, {"scenario": "fallback_safe_move"}) for m, _ in scored_moves]
    if requests_list:
        yield bp.sync(request=requests_list)

@bp.thread
def maneuver_piece_to_outpost(board, memory):
    my_color = board.turn
    enemy_color = not my_color
    requests_list = []
    
    outpost_squares = [chess.C4, chess.D4, chess.E4, chess.F4, 
                       chess.C5, chess.D5, chess.E5, chess.F5]
    
    for move in memory.cached_legal_moves:
        piece = board.piece_type_at(move.from_square)
        if piece and piece == chess.KNIGHT:
            if move.to_square in outpost_squares:
                if any(board.piece_type_at(a) and board.piece_type_at(a) == chess.PAWN and board.color_at(a) == my_color for a in board.attackers(my_color, move.to_square)):
                    enemy_pawn_attacks = False
                    for a in board.attackers(not my_color, move.to_square):
                        if board.piece_type_at(a) and board.piece_type_at(a) == chess.PAWN:
                            enemy_pawn_attacks = True
                            break
                    if not enemy_pawn_attacks:
                        requests_list.append(bp.BEvent(board.san(move), {"scenario": "maneuver_piece_to_outpost (Establishing unassailable central dominance)"}))

    if memory.active_plan == "knight_outpost":
        piece_on_target = board.piece_type_at(memory.plan_target_square)
        if piece_on_target and board.color_at(memory.plan_target_square) == my_color and piece_on_target == memory.plan_piece_type:
            memory.clear_plan()
        else:
            plan_alive = False
            for sq in chess.SQUARES:
                p = board.piece_type_at(sq)
                if p and board.color_at(sq) == my_color and p == memory.plan_piece_type:
                    for move in memory.cached_legal_moves:
                        if move.from_square == sq and move.to_square == memory.plan_target_square:
                            plan_alive = True
                            requests_list.append(bp.BEvent(board.san(move), {"scenario": f"maneuver_piece_to_outpost (Continuing plan: routing Knight to {chess.square_name(memory.plan_target_square)})"}))
                            break
                    if plan_alive: break
            if not plan_alive:
                memory.clear_plan()

    if memory.active_plan is None:
        for sq in chess.SQUARES:
            p = board.piece_type_at(sq)
            if p and board.color_at(sq) == my_color and p == chess.KNIGHT:
                outposts = [chess.E4, chess.D4, chess.E5, chess.D5, chess.C4, chess.F4, chess.C5, chess.F5]
                for move in memory.cached_legal_moves:
                    if move.from_square == sq and move.to_square in outposts:
                        board.push(move)
                        try:
                            is_safe = True
                            if board.is_attacked_by(enemy_color, move.to_square):
                                if len(board.attackers(enemy_color, move.to_square)) > len(board.attackers(my_color, move.to_square)):
                                    is_safe = False
                        finally:
                            board.pop()
                        
                        if is_safe:
                            memory.active_plan = "knight_outpost"
                            memory.plan_piece_type = chess.KNIGHT
                            memory.plan_target_square = move.to_square
                            memory.plan_path = []
                            requests_list.append(bp.BEvent(board.san(move), {"scenario": f"maneuver_piece_to_outpost (Initiating plan: routing Knight to {chess.square_name(move.to_square)})"}))
                            break
                        else:
                            path = plan_knight_route(sq, move.to_square)
                            if path and len(path) <= 3:
                                memory.active_plan = "knight_outpost"
                                memory.plan_piece_type = chess.KNIGHT
                                memory.plan_target_square = move.to_square
                                memory.plan_path = path
                                if memory.plan_path:
                                    first_step = memory.plan_path[0]
                                    for m in board.legal_moves:
                                        if m.from_square == sq and m.to_square == first_step:
                                            requests_list.append(bp.BEvent(board.san(m), {"scenario": f"maneuver_piece_to_outpost (Initiating multi-step plan: routing Knight to {chess.square_name(move.to_square)})"}))
                                            break
                                break
                if memory.active_plan: break

    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def push_passed_pawns(board, memory):
    requests_list = []
    my_color = board.turn
    
    for move in memory.cached_legal_moves:
        p = board.piece_type_at(move.from_square)
        if p and p == chess.PAWN:
            if is_passed_pawn(board, move.from_square, my_color):
                if not is_king_in_rule_of_square(board, move.from_square, my_color):
                    requests_list.append(bp.BEvent(board.san(move), {"scenario": "push_passed_pawns (Push Passed Pawn outside Rule of Square)"}))
                else:
                    board.push(move)
                    try:
                        defended = len(board.attackers(my_color, move.to_square)) > 0
                    finally:
                        board.pop()
                    if defended:
                        requests_list.append(bp.BEvent(board.san(move), {"scenario": "push_passed_pawns (Push Defended Passed Pawn)"}))
                    
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def blockade_passed_pawns(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    enemy_passed_pawns = []
    for sq in chess.SQUARES:
        p = board.piece_type_at(sq)
        if p and p == chess.PAWN and board.color_at(sq) == enemy_color:
            if is_passed_pawn(board, sq, enemy_color):
                enemy_passed_pawns.append(sq)
    if not enemy_passed_pawns:
        return
    for move in memory.cached_legal_moves:
        for ep_sq in enemy_passed_pawns:
            ep_rank = chess.square_rank(ep_sq)
            ep_file = chess.square_file(ep_sq)
            if enemy_color == chess.WHITE:
                blockade_sq = chess.square(ep_file, ep_rank + 1) if ep_rank < 7 else None
            else:
                blockade_sq = chess.square(ep_file, ep_rank - 1) if ep_rank > 0 else None
            if blockade_sq and move.to_square == blockade_sq:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "improve_pawn_structure (Blockade Passed Pawn)"}))
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def evict_opponent_outpost(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    outposts = [chess.E4, chess.D4, chess.E5, chess.D5, chess.C4, chess.F4, chess.C5, chess.F5]
    for sq in outposts:
        p = board.piece_type_at(sq)
        if p and p == chess.KNIGHT and board.color_at(sq) == enemy_color:
            for move in memory.cached_legal_moves:
                if move.to_square == sq:
                    requests_list.append(bp.BEvent(board.san(move), {"scenario": "create_threats (Evict Outpost Knight)"}))
                else:
                    mover = board.piece_type_at(move.from_square)
                    if mover and mover == chess.PAWN:
                        san_move = board.san(move)
                        board.push(move)
                        try:
                            if board.is_attacked_by(my_color, sq):
                                requests_list.append(bp.BEvent(san_move, {"scenario": "improve_pawn_structure (Pawn Break vs Outpost)"}))
                        finally:
                            board.pop()
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def rooks_to_seventh_rank(board, memory):
    requests_list = []
    my_color = board.turn
    target_rank = 6 if my_color == chess.WHITE else 1
    
    for move in memory.cached_legal_moves:
        piece = board.piece_type_at(move.from_square)
        if piece and piece == chess.ROOK:
            if chess.square_rank(move.to_square) == target_rank:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "rooks_to_seventh_rank (Invading enemy camp)"}))
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def intercept_passed_pawns(board, memory):
    """Detect enemy passed pawns within 3 squares of promotion and generate
    high-priority interception moves (capture, blockade, or guard the promotion square)."""
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color

    # Find all dangerous enemy passed pawns
    dangerous_pawns = []
    for sq in chess.SQUARES:
        p = board.piece_type_at(sq)
        if p and p == chess.PAWN and board.color_at(sq) == enemy_color:
            if is_passed_pawn(board, sq, enemy_color):
                rank = chess.square_rank(sq)
                if enemy_color == chess.WHITE:
                    dist_to_promo = 7 - rank
                else:
                    dist_to_promo = rank
                if dist_to_promo <= 3:
                    promo_sq = chess.square(chess.square_file(sq), 7 if enemy_color == chess.WHITE else 0)
                    dangerous_pawns.append((sq, dist_to_promo, promo_sq))

    if not dangerous_pawns:
        return

    for pawn_sq, dist, promo_sq in dangerous_pawns:
        pawn_file = chess.square_file(pawn_sq)
        pawn_rank = chess.square_rank(pawn_sq)

        # Check if the path to promotion is blocked by any piece
        is_blocked = False
        step = 1 if enemy_color == chess.WHITE else -1
        promo_rank = 7 if enemy_color == chess.WHITE else 0
        for r in range(pawn_rank + step, promo_rank + step, step):
            if board.piece_type_at(chess.square(pawn_file, r)) is not None:
                is_blocked = True
                break
                
        # Also, check if we securely control the promotion square
        my_attackers = list(board.attackers(my_color, promo_sq))
        enemy_attackers = list(board.attackers(enemy_color, promo_sq))
        
        # Remove attackers that are absolutely pinned to our King
        my_attackers = [sq for sq in my_attackers if not board.is_pinned(my_color, sq)]
        
        # The King cannot capture if the square is guarded by the opponent
        my_king_sq = board.king(my_color)
        if my_king_sq in my_attackers and enemy_attackers:
            my_attackers.remove(my_king_sq)
            
        if my_attackers and len(my_attackers) >= len(enemy_attackers):
            is_blocked = True

        if dist == 1:
            tier = "CRITICAL: Enemy pawn 1 step from promotion"
        elif dist == 2:
            tier = "Enemy pawn 2 steps from promotion"
        else:
            tier = "Enemy pawn approaching promotion"

        for move in memory.cached_legal_moves:
            san = board.san(move)

            # 1. Capture the pawn directly
            if move.to_square == pawn_sq:
                requests_list.append(bp.BEvent(san, {"scenario": f"intercept_passed_pawns ({tier})"}))
                continue

            if is_blocked:
                continue

            # 2. Block the pawn's path (land on the same file, between pawn and promotion)
            if chess.square_file(move.to_square) == pawn_file:
                to_rank = chess.square_rank(move.to_square)
                if enemy_color == chess.WHITE and pawn_rank < to_rank <= 7:
                    requests_list.append(bp.BEvent(san, {"scenario": f"intercept_passed_pawns ({tier})"}))
                    continue
                elif enemy_color == chess.BLACK and 0 <= to_rank < pawn_rank:
                    requests_list.append(bp.BEvent(san, {"scenario": f"intercept_passed_pawns ({tier})"}))
                    continue

            # 3. Control the promotion square with a heavy piece
            if move.to_square == promo_sq:
                moving_piece = board.piece_type_at(move.from_square)
                if moving_piece and moving_piece in [chess.ROOK, chess.QUEEN]:
                    requests_list.append(bp.BEvent(san, {"scenario": f"intercept_passed_pawns ({tier})"}))
                    continue

            # 4. Move King to intercept the passed pawn
            moving_piece = board.piece_type_at(move.from_square)
            if moving_piece and moving_piece == chess.KING:
                old_dist = chess.square_distance(move.from_square, promo_sq)
                new_dist = chess.square_distance(move.to_square, promo_sq)
                if new_dist < old_dist:
                    requests_list.append(bp.BEvent(san, {"scenario": f"intercept_passed_pawns ({tier})"}))

    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def corner_enemy_king(board, memory):
    """When we have a massive material advantage (+5 or more), systematically
    push the enemy King toward the board edge using a shrinking-box algorithm."""
    my_color = board.turn
    enemy_color = not my_color

    # Calculate material advantage
    my_material = 0
    enemy_material = 0
    for sq in chess.SQUARES:
        p = board.piece_type_at(sq)
        if p and p != chess.KING:
            val = PIECE_VALUES[p]
            if board.color_at(sq) == my_color:
                my_material += val
            else:
                enemy_material += val

    material_advantage = my_material - enemy_material
    if material_advantage < 5:
        return

    enemy_king_sq = board.king(enemy_color)
    my_king_sq = board.king(my_color)
    if enemy_king_sq is None or my_king_sq is None:
        return

    # Calculate enemy king edge distance (0 = on edge, 3 = center)
    ek_rank = chess.square_rank(enemy_king_sq)
    ek_file = chess.square_file(enemy_king_sq)
    enemy_edge_dist = min(ek_rank, 7 - ek_rank, ek_file, 7 - ek_file)

    # Count enemy king mobility before our move
    if not board.is_check():
        board.push(chess.Move.null())
        try:
            mobility_before = sum(1 for m in board.legal_moves
                                  if m.from_square == enemy_king_sq)
        finally:
            board.pop()
    else:
        mobility_before = 8

    scored_moves = []

    for move in memory.cached_legal_moves:
        san = board.san(move)
        moving_piece = board.piece_type_at(move.from_square)
        if not moving_piece:
            continue

        score = 0
        mobility_after = mobility_before
        mobility_reduction = 0

        board.push(move)
        try:
            # Check if this delivers checkmate
            if board.is_checkmate():
                scored_moves.append((san, 1000, "Checkmate"))
                continue

            # Count enemy king mobility after our move
            new_enemy_king_sq = board.king(enemy_color)
            if new_enemy_king_sq is None:
                continue

            mobility_after = sum(1 for m in board.legal_moves
                                 if m.from_square == new_enemy_king_sq)
            mobility_reduction = mobility_before - mobility_after
            score += mobility_reduction * 3

            # Reward moves that give check (forces king movement)
            if board.is_check():
                new_ek_rank = chess.square_rank(new_enemy_king_sq)
                new_ek_file = chess.square_file(new_enemy_king_sq)
                new_edge_dist = min(new_ek_rank, 7 - new_ek_rank, new_ek_file, 7 - new_ek_file)
                if new_edge_dist <= enemy_edge_dist:
                    score += 5
        finally:
            board.pop()

        # Reward our King approaching enemy King
        if moving_piece == chess.KING:
            old_dist = chess.square_distance(move.from_square, enemy_king_sq)
            new_dist = chess.square_distance(move.to_square, enemy_king_sq)
            if new_dist < old_dist and new_dist >= 2:
                score += 4

        # Reward heavy pieces cutting off ranks/files adjacent to enemy king
        if moving_piece in [chess.ROOK, chess.QUEEN]:
            to_rank = chess.square_rank(move.to_square)
            to_file = chess.square_file(move.to_square)
            if abs(to_rank - ek_rank) == 1 and to_file != ek_file:
                score += 3
            if abs(to_file - ek_file) == 1 and to_rank != ek_rank:
                score += 3

        if score > 0:
            if mobility_reduction > 2:
                reason = f"Restricting enemy King to {mobility_after} squares"
            elif moving_piece == chess.KING:
                reason = "King approach for mating net"
            else:
                reason = "Cutting off rank/file"
            scored_moves.append((san, score, reason))

    # Only propose the top 3 moves to avoid flooding the arbitrator
    scored_moves.sort(key=lambda x: x[1], reverse=True)
    requests_list = []
    for san, score, reason in scored_moves[:3]:
        requests_list.append(bp.BEvent(san, {"scenario": f"corner_enemy_king ({reason})"}))

    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def prophylactic_defense(board, memory):
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    
    enemy_mobility = {}
    for sq in chess.SQUARES:
        p = board.piece_type_at(sq)
        if p and board.color_at(sq) == enemy_color and p != chess.KING:
            mobility = len(board.attacks(sq))
            enemy_mobility[sq] = mobility
            
    if not enemy_mobility: return
    
    max_mobility_sq = max(enemy_mobility, key=enemy_mobility.get)
    max_mobility = enemy_mobility[max_mobility_sq]
    enemy_piece = board.piece_type_at(max_mobility_sq)
    piece_name = chess.piece_name(enemy_piece).capitalize()
    
    my_king_sq = board.king(my_color)
    active_xrays = []
    
    if my_king_sq is not None:
        for pt in [chess.QUEEN, chess.ROOK, chess.BISHOP]:
            for sq in board.pieces(pt, enemy_color):
                # Validate geometry match for piece type
                is_diag = abs(chess.square_rank(sq) - chess.square_rank(my_king_sq)) == abs(chess.square_file(sq) - chess.square_file(my_king_sq))
                is_straight = chess.square_rank(sq) == chess.square_rank(my_king_sq) or chess.square_file(sq) == chess.square_file(my_king_sq)
                
                if (pt == chess.BISHOP and not is_diag) or (pt == chess.ROOK and not is_straight):
                    continue
                    
                between_mask = chess.between(my_king_sq, sq)
                if between_mask and (between_mask & board.occupied).bit_count() == 1:
                    target_zone = between_mask | chess.BB_SQUARES[sq]
                    active_xrays.append((pt, between_mask, target_zone))

    for move in memory.cached_legal_moves:
        san = board.san(move)
        board.push(move)
        try:
        
            # Check mobility reduction (unchanged)
            new_piece = board.piece_type_at(max_mobility_sq)
            if new_piece and board.color_at(max_mobility_sq) == enemy_color and new_piece == enemy_piece:
                new_mobility = len(board.attacks(max_mobility_sq))
            else:
                new_mobility = 0
            mobility_reduced = max_mobility - new_mobility >= 2
        
        finally:
            board.pop()
        
        # Check True Prophylaxis (X-ray blocks)
        blocked_line = False
        moving_piece = board.piece_type_at(move.from_square)
        
        for piece_type, between_mask, target_zone in active_xrays:
            to_mask = chess.BB_SQUARES[move.to_square]
            from_mask = chess.BB_SQUARES[move.from_square]
            
            if moving_piece and moving_piece != chess.KING:
                # Reinforcing block or capturing attacker
                if (to_mask & target_zone) and not (from_mask & between_mask):
                    blocked_line = True
                    break
        
        if mobility_reduced:
            requests_list.append(bp.BEvent(san, {"scenario": f"prophylactic_defense (Reducing enemy {piece_name}'s mobility)"}))
        elif blocked_line:
            requests_list.append(bp.BEvent(san, {"scenario": f"prophylactic_defense (Blocking open lines/diagonals toward our king)"}))
            
    if requests_list: yield bp.sync(request=requests_list)

@bp.thread
def punish_bad_bishop(board, memory):
    if len(board.pieces(chess.PAWN, chess.WHITE)) + len(board.pieces(chess.PAWN, chess.BLACK)) < 10:
        return
        
    requests_list = []
    my_color = board.turn
    enemy_color = not my_color
    
    bad_bishop_square = None
    bad_bishop_is_light = False
    
    enemy_bishops = board.pieces(chess.BISHOP, enemy_color)
    enemy_pawns = board.pieces(chess.PAWN, enemy_color)
    
    for sq in enemy_bishops:
        is_light_squared = bool(chess.BB_LIGHT_SQUARES & chess.BB_SQUARES[sq])
        same_color_mask = chess.BB_LIGHT_SQUARES if is_light_squared else chess.BB_DARK_SQUARES
        
        same_color_pawns = int.bit_count(int(enemy_pawns) & same_color_mask)
        if same_color_pawns >= 3:
            bad_bishop_square = sq
            bad_bishop_is_light = is_light_squared
            break
                
    if bad_bishop_square is None:
        return
        
    for move in memory.cached_legal_moves:
        mover = board.piece_type_at(move.from_square)
        if not mover: continue
        
        if mover == chess.PAWN:
            to_is_light = bool(chess.BB_LIGHT_SQUARES & chess.BB_SQUARES[move.to_square])
            if to_is_light != bad_bishop_is_light:
                requests_list.append(bp.BEvent(board.san(move), {"scenario": "punish_bad_bishop (Restricting Bad Bishop)"}))
                
        if board.is_capture(move):
            target = board.piece_type_at(move.to_square)
            if target and target in (chess.KNIGHT, chess.BISHOP):
                if move.to_square != bad_bishop_square:
                    requests_list.append(bp.BEvent(board.san(move), {"scenario": "punish_bad_bishop (Trade Good for Good)"}))

    if requests_list:
        yield bp.sync(request=requests_list)

