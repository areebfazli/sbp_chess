import chess
from typing import List, Optional, Dict, Set, Tuple
from collections import deque

import cpp_search

PIECE_VALUES = (0, 1, 3, 3, 5, 9, 100)  # Indices match chess piece types 1-6. 0 is None.

CENTER_SCORE = [
    -3, -3, -3, -3, -3, -3, -3, -3,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -1,  0,  1,  2,  2,  1,  0, -1,
    -1,  0,  2,  3,  3,  2,  0, -1,
    -1,  0,  2,  3,  3,  2,  0, -1,
    -1,  0,  1,  2,  2,  1,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -3, -3, -3, -3, -3, -3, -3, -3
]

KNIGHT_PST = [
    -5, -4, -3, -3, -3, -3, -4, -5,
    -4, -2,  0,  1,  1,  0, -2, -4,
    -3,  1,  1,  2,  2,  1,  1, -3,
    -3,  0,  2,  3,  3,  2,  0, -3,
    -3,  1,  2,  3,  3,  2,  1, -3,
    -3,  0,  1,  2,  2,  1,  0, -3,
    -4, -2,  0,  0,  0,  0, -2, -4,
    -5, -4, -3, -3, -3, -3, -4, -5,
]

BISHOP_PST = [
    -2, -1, -1, -1, -1, -1, -1, -2,
    -1,  1,  0,  0,  0,  0,  1, -1,  # Slight bonus for fianchetto squares
    -1,  1,  1,  1,  1,  1,  1, -1,
    -1,  0,  2,  2,  2,  2,  0, -1,
    -1,  1,  1,  2,  2,  1,  1, -1,
    -1,  0,  1,  1,  1,  1,  0, -1,
    -1,  0,  0,  0,  0,  0,  0, -1,
    -2, -1, -1, -1, -1, -1, -1, -2,
]

PAWN_PST = [
     0,  0,  0,  0,  0,  0,  0,  0,
     1,  1,  1, -2, -2,  1,  1,  1,  # Penalize blocking d/e pawns
     1, -1, -1,  0,  0, -1, -1,  1,  # Penalize early flank pawn moves
     0,  0,  0,  2,  2,  0,  0,  0,
     0,  1,  1,  3,  3,  1,  1,  0,
     1,  1,  2,  3,  3,  2,  1,  1,
     5,  5,  5,  5,  5,  5,  5,  5,  # 7th rank — about to promote
     0,  0,  0,  0,  0,  0,  0,  0,
]

class EngineConfig:
    """Configuration class for the SBP engine settings."""
    SEARCH_DEPTH                = 5
    ENDGAME_SEARCH_DEPTH        = 7


class DualBoard(chess.Board):
    def __init__(self, fen: str = chess.STARTING_FEN, chess960: bool = False):
        self._sync_disabled = False
        super().__init__(fen, chess960=chess960)
        self.cpp_engine = cpp_search.Engine(self.fen())

    def push(self, move: chess.Move) -> None:
        self._sync_disabled = True
        try:
            super().push(move)
            if getattr(self, 'cpp_engine', None) and bool(move):
                self.cpp_engine.push_uci(move.uci())
        finally:
            self._sync_disabled = False

    def pop(self) -> chess.Move:
        self._sync_disabled = True
        try:
            move = super().pop()
            if getattr(self, 'cpp_engine', None) and bool(move):
                self.cpp_engine.pop()
            return move
        finally:
            self._sync_disabled = False

    def _sync_cpp(self) -> None:
        if self._sync_disabled:
            return
        if getattr(self, 'cpp_engine', None):
            self.cpp_engine = cpp_search.Engine(self.fen())

    def set_piece_at(self, square: chess.Square, piece: Optional[chess.Piece], promoted: bool = False) -> None:
        super().set_piece_at(square, piece, promoted)
        self._sync_cpp()

    def remove_piece_at(self, square: chess.Square) -> Optional[chess.Piece]:
        piece = super().remove_piece_at(square)
        self._sync_cpp()
        return piece

    def set_piece_map(self, pieces: Dict[chess.Square, chess.Piece]) -> None:
        super().set_piece_map(pieces)
        self._sync_cpp()

    def clear(self) -> None:
        super().clear()
        self._sync_cpp()

    def clear_board(self) -> None:
        super().clear_board()
        self._sync_cpp()

    def set_fen(self, fen: str) -> None:
        super().set_fen(fen)
        self._sync_cpp()

    @property
    def turn(self) -> chess.Color:
        return self._turn if hasattr(self, '_turn') else chess.WHITE

    @turn.setter
    def turn(self, value: chess.Color) -> None:
        self._turn = value
        self._sync_cpp()

class EngineMemory:
    """Memory structure to persist state and caches across engine moves."""
    def __init__(self) -> None:
        """Initialize the EngineMemory with empty caches and no active plan."""
        self.active_plan: Optional[str] = None
        self.plan_piece_type: Optional[int] = None
        self.plan_target_square: Optional[chess.Square] = None
        self.plan_path: List[chess.Square] = []
        # Position of the previous engine decision (root FEN, side to move, move stack).
        # The plan is kept only if the next decision continues that same game.
        self.plan_anchor: Optional[Tuple[str, chess.Color, Tuple[chess.Move, ...]]] = None
        self.cached_legal_moves: List[chess.Move] = []
        self.sound_sacrifices: Set[chess.Move] = set()
        self.threat_cache: Dict[Tuple[int, chess.Color], int] = {}
        self.eval_cache: Dict[Tuple[int, str], Tuple[float, float]] = {}
        self.unavoidable_threat_cache: Dict[Tuple[int, chess.Color], int] = {}
        self.see_cache: Dict[Tuple[int, chess.Square, chess.Color], int] = {}
        self.move_history: List[Tuple[chess.Square, chess.Square]] = []
        
    def clear_plan(self) -> None:
        """Clear the currently active plan and its associated metadata."""
        self.active_plan = None
        self.plan_piece_type = None
        self.plan_target_square = None
        self.plan_path = []

    def update_ply_state(self, board: chess.Board) -> None:
        """
        Update the ply state and clear transient caches for the new turn.

        The plan state (active_plan, plan_piece_type, plan_target_square,
        plan_path) persists between the engine's moves, so strategic B-threads
        can continue it. It is dropped when this position does not continue
        the game of the previous decision (different root position, different
        side to move, or a move stack that does not extend the previous one).
        Plan validity in the current position is checked by the B-thread itself.

        Args:
            board: The current chess board state.
        """
        anchor = (board.root().fen(), board.turn, tuple(board.move_stack))
        prev = self.plan_anchor
        continues_game = (
            prev is not None
            and prev[0] == anchor[0]
            and prev[1] == anchor[1]
            and len(prev[2]) < len(anchor[2])
            and anchor[2][:len(prev[2])] == prev[2]
        )
        if not continues_game:
            self.clear_plan()
        self.plan_anchor = anchor
        self.cached_legal_moves = list(board.legal_moves)
        self.sound_sacrifices.clear()
        if len(self.threat_cache) > 100_000: self.threat_cache.clear()
        if len(self.eval_cache) > 100_000: self.eval_cache.clear()
        if len(self.unavoidable_threat_cache) > 100_000: self.unavoidable_threat_cache.clear()
        if len(self.see_cache) > 100_000: self.see_cache.clear()
        self.move_history = [(m.from_square, m.to_square) for m in board.move_stack[-8:]]

def plan_knight_route(start_sq: chess.Square, end_sq: chess.Square) -> List[chess.Square]:
    """
    Calculate the shortest path for a knight between two squares.

    Args:
        start_sq: The starting square index.
        end_sq: The destination square index.

    Returns:
        A list of squares representing the path from start to end, excluding the start square.
    """
    queue = deque([(start_sq, [])])
    visited = set([start_sq])
    while queue:
        curr, path = queue.popleft()
        if curr == end_sq:
            return path
        for step in [17, 15, 10, 6, -17, -15, -10, -6]:
            next_sq = curr + step
            if 0 <= next_sq <= 63 and abs(chess.square_file(curr) - chess.square_file(next_sq)) <= 2:
                if next_sq not in visited:
                    visited.add(next_sq)
                    queue.append((next_sq, path + [next_sq]))
    return []

def get_pawn_structure_score(board: chess.Board, color: chess.Color) -> float:
    score = 0.0
    pawns_bb = board.pawns & board.occupied_co[color]
    if not pawns_bb: return 0.0
    for sq in chess.SquareSet(pawns_bb):
        file_idx = chess.square_file(sq)
        rank_idx = chess.square_rank(sq)
        file_mask = chess.BB_FILES[file_idx]
        if (pawns_bb & file_mask).bit_count() > 1:
            score -= 0.5
        adj_files = 0
        if file_idx > 0: adj_files |= chess.BB_FILES[file_idx - 1]
        if file_idx < 7: adj_files |= chess.BB_FILES[file_idx + 1]
        if not (pawns_bb & adj_files):
            score -= 0.5
        else:
            is_backward = True
            for other_sq in chess.SquareSet(pawns_bb & adj_files):
                other_rank = chess.square_rank(other_sq)
                if (color == chess.WHITE and other_rank <= rank_idx) or (color == chess.BLACK and other_rank >= rank_idx):
                    is_backward = False
                    break
            if is_backward:
                score -= 0.5
    return score

def static_exchange_evaluation(board: chess.Board, square: chess.Square, attacker_color: chess.Color, memory: Optional['EngineMemory'] = None) -> int:
    """
    Perform a Static Exchange Evaluation (SEE) on a specific square.

    Evaluates the material outcome of a sequence of captures on the square.

    Args:
        board: The current chess board state.
        square: The target square for evaluation.
        attacker_color: The color of the player initiating the captures.
        memory: Optional EngineMemory for caching.

    Returns:
        The material gain from the exchange.
    """
    if memory:
        cache_key = (board._transposition_key(), square, attacker_color)
        if cache_key in memory.see_cache:
            return memory.see_cache[cache_key]

    cpp_eng = getattr(board, 'cpp_engine', None)
    if cpp_eng is None:
        cpp_eng = cpp_search.Engine(board.fen())
    thc_sq = (7 - (square // 8)) * 8 + (square % 8)
    result = cpp_eng.see(thc_sq, bool(attacker_color))
    if memory:
        memory.see_cache[cache_key] = result
    return result

def get_unavoidable_threat(board: chess.Board, color: chess.Color, memory: 'EngineMemory') -> int:
    """
    Calculate the unavoidable material threat against a specific color.

    Args:
        board: The current chess board state.
        color: The color facing the threats.
        memory: EngineMemory for caching.

    Returns:
        The total value of unavoidable threats.
    """
    cache_key = (board._transposition_key(), color)
    if cache_key in memory.unavoidable_threat_cache:
        return memory.unavoidable_threat_cache[cache_key]

    enemy_color = not color
    threats = []
    unsaveable_threats = []
    
    base_total_threat = get_total_threat(board, color, memory)
    if base_total_threat == 0:
        return 0
        
    pushed_null = False
    if board.turn != color:
        if board.is_check():
            return 0
        board.push(chess.Move.null())
        pushed_null = True
        
    try:
        moves_to_check = list(board.legal_moves)
            
        pieces_to_check = board.occupied_co[color] & ~board.kings
        for sq in chess.SquareSet(pieces_to_check):
            if board.is_attacked_by(enemy_color, sq):
                gain = static_exchange_evaluation(board, sq, enemy_color, memory)
                if gain > 0:
                    has_escape = False
                    for move in moves_to_check:
                        if move.from_square == sq:
                            board.push(move)
                            try:
                                if static_exchange_evaluation(board, move.to_square, enemy_color, memory) <= 0:
                                    has_escape = True
                            finally:
                                board.pop()
                            if has_escape:
                                break
                    if not has_escape:
                        unsaveable_threats.append(gain)
                    else:
                        threats.append(gain)
                        
        promo_threat = 0
        pawns = board.pieces(chess.PAWN, enemy_color)
        promo_rank = chess.BB_RANK_7 if enemy_color == chess.WHITE else chess.BB_RANK_2
        if pawns & promo_rank:
            promo_threat = 8
                
        if promo_threat > 0:
            has_promo_escape = False
            for move in moves_to_check:
                board.push(move)
                try:
                    pawns = board.pieces(chess.PAWN, enemy_color)
                    promo_rank = chess.BB_RANK_7 if enemy_color == chess.WHITE else chess.BB_RANK_2
                    if not (pawns & promo_rank):
                        has_promo_escape = True
                finally:
                    board.pop()
                if has_promo_escape:
                    break
            if not has_promo_escape:
                unsaveable_threats.append(promo_threat)
    finally:
        if pushed_null:
            board.pop()
            
    if not threats and not unsaveable_threats:
        return 0
        
    total_threat = sum(unsaveable_threats) + sum(threats)
    
    if board.turn == color:
        if board.is_check():
            return total_threat
        max_saveable = max(threats) if threats else 0
        return total_threat - max_saveable
    else:
        all_threats = unsaveable_threats + threats
        if len(all_threats) <= 1:
            return total_threat
        else:
            opponent_capture = max(all_threats)
            remaining_threats = threats.copy()
            if opponent_capture in remaining_threats:
                remaining_threats.remove(opponent_capture)
            max_saveable_next = max(remaining_threats) if remaining_threats else 0
            result = total_threat - max_saveable_next
            memory.unavoidable_threat_cache[cache_key] = result
            return result

def get_total_threat(board: chess.Board, color: chess.Color, memory: 'EngineMemory') -> int:
    """
    Calculate the total potential material threat against a specific color.

    Args:
        board: The current chess board state.
        color: The color facing the threats.
        memory: EngineMemory for caching.

    Returns:
        The total value of all threats.
    """
    cache_key = (board._transposition_key(), color)
    if cache_key in memory.threat_cache:
        return memory.threat_cache[cache_key]
        
    total_threat = 0
    enemy_color = not color
    
    pieces_to_check = board.occupied_co[color] & ~board.kings
    for sq in chess.SquareSet(pieces_to_check):
        if board.is_attacked_by(enemy_color, sq):
            gain = static_exchange_evaluation(board, sq, enemy_color, memory)
            if gain > 0:
                total_threat += gain
                
    pawns = board.pieces(chess.PAWN, enemy_color)
    promo_rank = chess.BB_RANK_7 if enemy_color == chess.WHITE else chess.BB_RANK_2
    if pawns & promo_rank:
        total_threat += 8
            
    memory.threat_cache[cache_key] = total_threat
    return total_threat

PASSED_PAWN_MASKS = {chess.WHITE: [0]*64, chess.BLACK: [0]*64}
for color in [chess.WHITE, chess.BLACK]:
    for sq in range(64):
        file_idx = chess.square_file(sq)
        rank = chess.square_rank(sq)
        file_mask = chess.BB_FILES[file_idx]
        if file_idx > 0: file_mask |= chess.BB_FILES[file_idx - 1]
        if file_idx < 7: file_mask |= chess.BB_FILES[file_idx + 1]
        rank_mask = 0
        if color == chess.WHITE:
            for r in range(rank + 1, 8): rank_mask |= chess.BB_RANKS[r]
        else:
            for r in range(0, rank): rank_mask |= chess.BB_RANKS[r]
        PASSED_PAWN_MASKS[color][sq] = file_mask & rank_mask

def is_passed_pawn(board: chess.Board, sq: chess.Square, color: chess.Color) -> bool:
    enemy_pawns = board.pawns & board.occupied_co[not color]
    return (PASSED_PAWN_MASKS[color][sq] & enemy_pawns) == 0

def get_king_sector(board: chess.Board, color: chess.Color) -> List[chess.Square]:
    """
    Get the squares adjacent to the king's current position.

    Args:
        board: The current chess board state.
        color: The color of the king.

    Returns:
        A list of squares in the 3x3 sector around the king.
    """
    king_sq = board.king(color)
    if king_sq is None: return []
    file_idx = chess.square_file(king_sq)
    rank_idx = chess.square_rank(king_sq)
    sector = []
    for f in range(max(0, file_idx-1), min(8, file_idx+2)):
        for r in range(max(0, rank_idx-1), min(8, rank_idx+2)):
            sector.append(chess.square(f, r))
    return sector

def is_king_in_rule_of_square(board: chess.Board, sq: chess.Square, my_color: chess.Color) -> bool:
    """
    Determine if the enemy king is within the 'rule of the square' for a passed pawn.

    Args:
        board: The current chess board state.
        sq: The square of the pawn.
        my_color: The color of the pawn.

    Returns:
        True if the enemy king can catch the pawn, False otherwise.
    """
    enemy_king_sq = board.king(not my_color)
    if enemy_king_sq is None: return False
    pawn_rank = chess.square_rank(sq)
    dist_to_promo = 7 - pawn_rank if my_color == chess.WHITE else pawn_rank
    if pawn_rank == (1 if my_color == chess.WHITE else 6):
        dist_to_promo -= 1
    promo_sq = chess.square(chess.square_file(sq), 7 if my_color == chess.WHITE else 0)
    king_dist = max(abs(chess.square_rank(enemy_king_sq) - chess.square_rank(promo_sq)), 
                    abs(chess.square_file(enemy_king_sq) - chess.square_file(promo_sq)))
    return king_dist <= dist_to_promo
