import chess
import bppy as bp
from ..core import (
    PIECE_VALUES,
    static_exchange_evaluation,
    get_unavoidable_threat
)

@bp.thread
def prevent_blunders(board, memory):
    blocked_moves = []
    semantic_reasons = {}
    my_color = board.turn
    enemy_color = not my_color
    
    threat_before = get_unavoidable_threat(board, my_color, memory)
    
    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        moving_piece = board.piece_type_at(move.from_square)
        if not moving_piece: continue
        
        is_capture = board.is_capture(move)
        material_gain = 0
        if is_capture:
            if board.is_en_passant(move):
                material_gain += PIECE_VALUES[chess.PAWN]
            else:
                captured = board.piece_type_at(move.to_square)
                if captured:
                    material_gain += PIECE_VALUES[captured]
        if move.promotion:
            material_gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
                
        board.push(move)
        try:
            is_suicide = False
            if not is_capture:
                if static_exchange_evaluation(board, move.to_square, enemy_color) > 0:
                    is_suicide = True
                        
            if is_suicide and san_move not in memory.sound_sacrifices:
                blocked_moves.append(san_move)
                semantic_reasons[san_move] = f"prevent_blunders (Moving to {chess.square_name(move.to_square)} is suicidal)"
            else:
                allows_mate = False
                for enemy_reply in board.legal_moves:
                    board.push(enemy_reply)
                    try:
                        if board.is_checkmate():
                            allows_mate = True
                    finally:
                        board.pop()
                    if allows_mate: break

                if allows_mate:
                    blocked_moves.append(san_move)
                    semantic_reasons[san_move] = f"prevent_blunders (Move allows opponent to execute a forced Checkmate-in-1)"
                else:
                    threat_after = get_unavoidable_threat(board, my_color, memory)
                    if (material_gain - threat_after) < -(max(0, threat_before) + 0.5):
                        if san_move in memory.sound_sacrifices:
                            continue
                        blocked_moves.append(san_move)
                        semantic_reasons[san_move] = f"prevent_blunders (Move results in a net tactical loss: {material_gain} - {threat_after} < {-max(0, threat_before)})"
        finally:
            board.pop()

    if blocked_moves:
        blocked_set = set(blocked_moves)
        yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_set), scenario="prevent_blunders", semantic_reasons=semantic_reasons)

@bp.thread
def prevent_king_shield_weakness(board, memory):
    blocked_moves = []
    semantic_reasons = {}
    my_color = board.turn
    
    king_sq = board.king(my_color)
    if king_sq is not None:
        file_idx = chess.square_file(king_sq)
        is_kingside = (file_idx >= 6)
        is_queenside = (file_idx <= 2)
        
        queens_on_board = bool(board.pieces(chess.QUEEN, chess.WHITE) | board.pieces(chess.QUEEN, chess.BLACK))
        if is_kingside or is_queenside:
            shield_files = [5, 6, 7] if is_kingside else [0, 1, 2]
            for move in memory.cached_legal_moves:
                p = board.piece_type_at(move.from_square)
                if p and p == chess.PAWN:
                    if chess.square_file(move.from_square) in shield_files:
                        from_rank = chess.square_rank(move.from_square)
                        is_base_pawn = (my_color == chess.WHITE and from_rank == 1) or (my_color == chess.BLACK and from_rank == 6)
                        if queens_on_board and is_base_pawn:
                            if not board.is_capture(move):
                                # If the pawn is actively under attack, allow pushing it to defend/evade
                                if len(board.attackers(not my_color, move.from_square)) == 0:
                                    san = board.san(move)
                                    blocked_moves.append(san)
                                    semantic_reasons[san] = "prevent_king_shield_weakness (Do not push pawns in front of castled King unless attacked)"
                            
    if blocked_moves:
        blocked_set = set(blocked_moves)
        yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_set), semantic_reasons=semantic_reasons)

@bp.thread
def prevent_center_surrender(board, memory):
    # EXCEPTION: Do not enforce during the opening to allow standard theory (e.g. Queen's Gambit)
    if board.fullmove_number <= 10:
        return

    blocked_moves = []
    semantic_reasons = {}
    for move in memory.cached_legal_moves:
        if board.is_capture(move):
            p = board.piece_type_at(move.from_square)
            if p and p == chess.PAWN:
                from_file = chess.square_file(move.from_square)
                to_file = chess.square_file(move.to_square)
                if from_file in [3, 4] and to_file in [2, 5]:
                    captured_is_pawn = False
                    if board.is_en_passant(move):
                        captured_is_pawn = True
                    else:
                        captured = board.piece_type_at(move.to_square)
                        if captured and captured == chess.PAWN:
                            captured_is_pawn = True
                            
                    if captured_is_pawn:
                        san = board.san(move)
                        blocked_moves.append(san)
                        semantic_reasons[san] = "prevent_center_surrender (Do not trade center pawn for flank pawn)"
                        
    if blocked_moves:
        blocked_set = set(blocked_moves)
        yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_set), semantic_reasons=semantic_reasons)

@bp.thread
def repetition_tracking(board, memory):
    requests = []
    blocked_set = set()
    my_color = board.turn
    enemy_color = not my_color
    my_mat = sum(len(board.pieces(pt, my_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    en_mat = sum(len(board.pieces(pt, enemy_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    for move in memory.cached_legal_moves:
        san_move = board.san(move)
        board.push(move)
        try:
            is_rep = board.can_claim_threefold_repetition() or board.is_repetition(2)
        finally:
            board.pop()
        if is_rep:
            if my_mat > en_mat + 1:
                blocked_set.add(san_move)
            elif my_mat < en_mat - 1:
                requests.append(bp.BEvent(san_move, {"scenario": "fallback_safe_move (Seek Repetition)"}))
    if blocked_set or requests:
        yield bp.sync(
            request=requests if requests else None,
            block=bp.EventSet(lambda e: e.name in blocked_set) if blocked_set else bp.EventSet(lambda e: False),
            semantic_reasons={m: "Avoid repetition when winning" for m in blocked_set}
        )

@bp.thread
def prevent_stalemate(board, memory):
    blocked = []
    my_color = board.turn
    enemy_color = not my_color
    my_mat = sum(len(board.pieces(pt, my_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    en_mat = sum(len(board.pieces(pt, enemy_color)) * PIECE_VALUES[pt] for pt in chess.PIECE_TYPES)
    if my_mat > en_mat:
        for move in memory.cached_legal_moves:
            san_move = board.san(move)
            board.push(move)
            try:
                if board.is_stalemate():
                    blocked.append(san_move)
            finally:
                board.pop()
    if blocked:
        blocked_set = set(blocked)
        yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_set), semantic_reasons={m: "prevent_stalemate (Prevent stalemate when winning)" for m in blocked})

@bp.thread
def preserve_bishop_pair(board, memory):
    my_color = board.turn
    enemy_color = not my_color
    my_bishops = len(board.pieces(chess.BISHOP, my_color))
    enemy_bishops = len(board.pieces(chess.BISHOP, enemy_color))
    
    if my_bishops == 2 and enemy_bishops < 2:
        blocked_moves = []
        semantic_reasons = {}
        for move in memory.cached_legal_moves:
            p = board.piece_type_at(move.from_square)
            if p and p == chess.BISHOP:
                is_capture = board.is_capture(move)
                gain = 0
                if is_capture:
                    captured = board.piece_type_at(move.to_square)
                    if captured:
                        gain = PIECE_VALUES[captured]
                
                board.push(move)
                try:
                    enemy_attackers = board.attackers(enemy_color, move.to_square)
                    see_enemy = static_exchange_evaluation(board, move.to_square, enemy_color) if enemy_attackers else 0
                finally:
                    board.pop()
                
                if enemy_attackers and see_enemy >= 0:
                    net_gain = gain - see_enemy
                    if net_gain <= 0:
                        san_move = board.san(move)
                        blocked_moves.append(san_move)
                        semantic_reasons[san_move] = "preserve_bishop_pair (Trading Bishop breaks our Bishop Pair — +0.5 pawn advantage lost)"
                        
        if blocked_moves:
            blocked_set = set(blocked_moves)
            yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_set), semantic_reasons=semantic_reasons)
