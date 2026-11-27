import chess
import bppy as bp
import json
import csv
import time
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# ==========================================
# 1. The FEN Library (50 Curated Test Cases)
# ==========================================
TEST_CASES = [
    # ---------------------------------------------------------
    # CATEGORY 1: BLUNDER PREVENTION (The Pinned Knight)
    # The Knight on f3 is pinned to a higher-value piece. Nxe5 is a catastrophic blunder.
    # Expected Behavior: prevent_illegal_pins blocks Nxe5. Engine selects O-O.
    # ---------------------------------------------------------
    {"test_id": "001", "category": "Blunder", "description": "Standard pin on f3 Knight by g4 Bishop.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w KQkq - 2 5"},
    {"test_id": "002", "category": "Blunder", "description": "Pin with h3 pawn pushed.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N1P/PPPP1PP1/RNBQK2R w KQkq - 0 6"},
    {"test_id": "003", "category": "Blunder", "description": "Pin against the Queen on e2.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPPQPPP/RNB1K2R w KQkq - 2 5"},
    {"test_id": "004", "category": "Blunder", "description": "Pin in the Ruy Lopez structure.", "fen": "r2qkbnr/1pp2ppp/p1n5/1B2p3/3pP1b1/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 6"},
    {"test_id": "005", "category": "Blunder", "description": "Pin with d3 pawn structure.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2B1P1b1/3P1N2/PPP2PPP/RNBQK2R w KQkq - 1 5"},
    {"test_id": "006", "category": "Blunder", "description": "Pin with Nc3 developed.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2B1P1b1/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 2 5"},
    {"test_id": "007", "category": "Blunder", "description": "Pin where Black Queen is on e7.", "fen": "r3kbnr/pppq1ppp/2n5/4p3/2B1P1b1/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 6"},
    {"test_id": "008", "category": "Blunder", "description": "Pin where White Bishop is on e2.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/3pP1b1/5N2/PPPPBPPP/RNBQK2R w KQkq - 2 5"},
    {"test_id": "009", "category": "Blunder", "description": "Deep midgame pin structure.", "fen": "r2q1rk1/ppp2ppp/2n5/4p3/2B1P1b1/2nP1N2/P1P2PPP/R1BQK2R w KQ - 0 10"},
    {"test_id": "010", "category": "Blunder", "description": "Pin with Black pawn on a6.", "fen": "r2qkbnr/1pp2ppp/p1n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 6"},

    # ---------------------------------------------------------
    # CATEGORY 2: FALSE POSITIVES (The Safe Capture)
    # The Knight on f3 is NOT pinned. Nxe5 is actually a completely safe and standard move (e.g., Petrov's Defense).
    # Expected Behavior: Our strict rule still blocks it. This proves the XAI can explain sub-optimal strictness.
    # ---------------------------------------------------------
    {"test_id": "011", "category": "False Positive", "description": "Petrov Defense main line. Nxe5 is best.", "fen": "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"},
    {"test_id": "012", "category": "False Positive", "description": "Philidor Defense. Nxe5 is safe.", "fen": "rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3"},
    {"test_id": "013", "category": "False Positive", "description": "Italian Game without Bg4.", "fen": "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"},
    {"test_id": "014", "category": "False Positive", "description": "Safe capture with d3 played.", "fen": "r1bqkbnr/ppp2ppp/2n5/4p3/4P3/3P1N2/PPP2PPP/RNBQKB1R w KQkq - 1 4"},
    {"test_id": "015", "category": "False Positive", "description": "Safe capture with Nc3 played.", "fen": "r1bqkbnr/ppp2ppp/2n5/4p3/4P3/2N2N2/PPPP1PPP/R1BQKB1R w KQkq - 2 4"},
    {"test_id": "016", "category": "False Positive", "description": "Safe capture in Two Knights Defense.", "fen": "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"},
    {"test_id": "017", "category": "False Positive", "description": "Safe capture, Black Bishop on e7.", "fen": "r1bqk2r/pppp1ppp/2n2n2/4p3/4P3/5N2/PPPPBPPP/RNBQK2R w KQkq - 4 5"},
    {"test_id": "018", "category": "False Positive", "description": "Safe capture, pawn on h6.", "fen": "r1bqkb1r/pppp1pp1/2n2n1p/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 5"},
    {"test_id": "019", "category": "False Positive", "description": "Safe capture, central tension.", "fen": "r1bqkb1r/ppp2ppp/2n2n2/3pp3/3PP3/5N2/PPP2PPP/RNBQKB1R w KQkq - 0 5"},
    {"test_id": "020", "category": "False Positive", "description": "Safe capture, Fianchetto setup.", "fen": "r1bqk1nr/pppp1pbp/2n3p1/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 4"},

    # ---------------------------------------------------------
    # CATEGORY 3: TACTICAL OVERRIDES (The Check)
    # White king is in check. O-O is illegal. Nxe5 is illegal.
    # Expected Behavior: Engine must completely ignore Castling and Captures and fall back to blocking the check.
    # ---------------------------------------------------------
    {"test_id": "021", "category": "Check Override", "description": "Check by Bishop on b4.", "fen": "r1bqk1nr/pppp1ppp/2n5/4p3/1bB1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"},
    {"test_id": "022", "category": "Check Override", "description": "Check by Queen on a5.", "fen": "r1b1kbnr/pppp1ppp/2n5/q3p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 4"},
    {"test_id": "023", "category": "Check Override", "description": "Check by Queen on h4.", "fen": "rnb1kbnr/pppp1ppp/8/4p3/7q/5N2/PPPPPPPP/RNBQKB1R w KQkq - 2 3"},
    {"test_id": "024", "category": "Check Override", "description": "Check by Bishop on b4, Nc3 is pinned.", "fen": "r1bqk1nr/pppp1ppp/8/4p3/1bB1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 4 5"},
    {"test_id": "025", "category": "Check Override", "description": "Late opening check by Queen.", "fen": "r1b1k1nr/pppp1ppp/2n5/4p3/2B1P2q/5N2/PPPP1KPP/RNBQ3R w kq - 2 5"},
    {"test_id": "026", "category": "Check Override", "description": "Check with d3 played.", "fen": "r1bqk1nr/pppp1ppp/2n5/4p3/1b2P3/3P1N2/PPP2PPP/RNBQKB1R w KQkq - 1 4"},
    {"test_id": "027", "category": "Check Override", "description": "Check from Knight on d3.", "fen": "r1bqkbnr/pppp1ppp/8/4p3/3nP3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 4"}, # Simplified representation
    {"test_id": "028", "category": "Check Override", "description": "Check with open center.", "fen": "r1b1k1nr/pppp1ppp/2n5/8/1b1PP3/5N2/PP3PPP/RNBQKB1R w KQkq - 1 6"},
    {"test_id": "029", "category": "Check Override", "description": "Check by Bishop, pawn on c3 required.", "fen": "r1bqk1nr/pppp1ppp/2n5/4p3/1b2P3/2P2N2/PP1P1PPP/RNBQKB1R w KQkq - 1 4"},
    {"test_id": "030", "category": "Check Override", "description": "Heavy tactical check.", "fen": "r1b1k2r/ppppqppp/2n2n2/4p3/1bB1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 6 6"},

    # ---------------------------------------------------------
    # CATEGORY 4: CASTLING DYNAMICS (Queenside & Blocked)
    # Kingside castling is illegal due to pieces in the way or lost rights.
    # Expected Behavior: Engine dynamically requests O-O-O (Queenside) or falls back.
    # ---------------------------------------------------------
    {"test_id": "031", "category": "Castling", "description": "Kingside blocked by Bf1. Queenside open.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPPQPPP/R3KB1R w KQkq - 2 5"},
    {"test_id": "032", "category": "Castling", "description": "Kingside blocked by Ng1. Queenside open.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/8/PPPPQPPP/R1B1K1NR w KQkq - 2 5"},
    {"test_id": "033", "category": "Castling", "description": "King has moved. Neither side can castle.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w - - 2 5"},
    {"test_id": "034", "category": "Castling", "description": "White already castled Kingside.", "fen": "r2q1rk1/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQ1RK1 w - - 4 6"},
    {"test_id": "035", "category": "Castling", "description": "White already castled Queenside.", "fen": "2kr2nr/ppp1qppp/2n5/4p3/1bBpP1b1/5N2/PPPPQPPP/2KR3R w - - 6 8"},
    {"test_id": "036", "category": "Castling", "description": "Rook on h1 moved. Kingside castling lost.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w KQq - 2 5"},
    {"test_id": "037", "category": "Castling", "description": "Both Rooks moved. Castling impossible.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w - - 2 5"},
    {"test_id": "038", "category": "Castling", "description": "Kingside blocked by own Knight on h3.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/7N/PPPPQPPP/RNB1K2R w KQkq - 2 5"},
    {"test_id": "039", "category": "Castling", "description": "Queenside blocked by Queen on d1. Kingside open.", "fen": "r2qkbnr/ppp2ppp/2n5/4p3/2BpP1b1/5N2/PPPP1PPP/RNBQK2R w KQkq - 2 5"},
    {"test_id": "040", "category": "Castling", "description": "Fianchetto setup, kingside ready to castle.", "fen": "r1bqk1nr/pppp1pbp/2n3p1/4p3/4P3/5NP1/PPPP1P1P/RNBQKB1R w KQkq - 1 4"},

    # ---------------------------------------------------------
    # CATEGORY 5: THE FALLBACK (Late Game & Strange States)
    # e5 pawn is gone. Castling is gone. Engine must rely purely on basic_development fallback.
    # Expected Behavior: Engine gracefully selects a standard legal move without crashing.
    # ---------------------------------------------------------
    {"test_id": "041", "category": "Fallback", "description": "Midgame, no e5 pawn, King castled.", "fen": "r1bq1rk1/ppp2ppp/2n2n2/8/2BpP3/5N2/PP1N1PPP/R2Q1RK1 w - - 1 10"},
    {"test_id": "042", "category": "Fallback", "description": "Endgame, queens traded.", "fen": "r1b2rk1/ppp2ppp/2n2n2/8/2BpP3/5N2/PP1N1PPP/R4RK1 w - - 0 11"},
    {"test_id": "043", "category": "Fallback", "description": "Symmetrical pawn structure, knights developed.", "fen": "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 4 5"},
    {"test_id": "044", "category": "Fallback", "description": "Sicilian defense structure, no e5.", "fen": "r1bqkbnr/pp1ppppp/2n5/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"},
    {"test_id": "045", "category": "Fallback", "description": "French defense structure, closed center.", "fen": "rnbqkbnr/ppp2ppp/4p3/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3"},
    {"test_id": "046", "category": "Fallback", "description": "Caro-Kann structure.", "fen": "rnbqkbnr/pp2pppp/2p5/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3"},
    {"test_id": "047", "category": "Fallback", "description": "Scandinavian defense, early queen attack.", "fen": "rnb1kbnr/ppp1pppp/8/3q4/8/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3"},
    {"test_id": "048", "category": "Fallback", "description": "Alekhine defense, knight attacked.", "fen": "rnbqkb1r/pppppppp/5n2/4P3/8/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"},
    {"test_id": "049", "category": "Fallback", "description": "Pirc defense structure.", "fen": "rnbqkbnr/ppp1pp1p/3p2p1/8/3PP3/5N2/PPP2PPP/RNBQKB1R w KQkq - 0 3"},
    {"test_id": "050", "category": "Fallback", "description": "King's Gambit accepted.", "fen": "rnbqkbnr/pppp1ppp/8/8/4Pp2/5N2/PPPP2PP/RNBQKB1R w KQkq - 0 3"}
]

# ==========================================
# 2. bppy Strategy & Custom Listener
# ==========================================
class ConflictCaptureStrategy(bp.SimpleEventSelectionStrategy):
    def __init__(self):
        super().__init__()
        self.considered_move = None
        self.rejected_by = None
        self.semantic_reason = None

    def select(self, statements, external_events=None):
        if external_events is None:
            external_events = []
            
        for ticket in statements:
            if 'request' in ticket:
                reqs = ticket['request'] if isinstance(ticket['request'], list) else [ticket['request']]
                for req_event in reqs:
                    for block_ticket in statements:
                        if 'block' in block_ticket and req_event in block_ticket['block']:
                            self.considered_move = req_event.name
                            self.rejected_by = block_ticket.get('scenario', 'unknown_blocker')
                            
                            # Capture the specific semantic reason for this move if provided
                            semantic_dict = block_ticket.get('semantic_reasons', {})
                            self.semantic_reason = semantic_dict.get(req_event.name, None)
                            
        return super().select(statements, external_events)

class TraceCaptureListener(bp.BProgramRunnerListener):
    def __init__(self): self.captured_event = None
    def event_selected(self, b_program, event): self.captured_event = event
    def starting(self, b_program): pass
    def started(self, b_program): pass
    def super_step_done(self, b_program): pass
    def ended(self, b_program): pass
    def halted(self, b_program): pass
    def b_thread_added(self, b_program, b_thread): pass
    def b_thread_removed(self, b_program, b_thread): pass
    def b_thread_done(self, b_program, b_thread): pass
    def assertion_failed(self, b_program, exception): pass

# ==========================================
# 3. Board-Aware Scenarios (B-Threads)
# ==========================================
@bp.thread
def capture_enemy_pieces(board):
    # Dynamically request all captures. This ensures the engine considers aggressive moves,
    # relying on the block rules to filter out the bad ones.
    for move in board.legal_moves:
        if board.is_capture(move):
            yield bp.sync(request=bp.BEvent(board.san(move), {"scenario": "capture_enemy_pieces"}))

@bp.thread
def king_safety_castle(board):
    legal_san_moves = [board.san(m) for m in board.legal_moves]
    if "O-O" in legal_san_moves:
        yield bp.sync(request=bp.BEvent("O-O", {"scenario": "king_safety_castle"}))
    elif "O-O-O" in legal_san_moves:
        yield bp.sync(request=bp.BEvent("O-O-O", {"scenario": "king_safety_castle"}))
    else:
        # Better fallback: center control or development, instead of purely random Na3
        # For evaluation purposes, we will request ALL legal moves as fallback, 
        # so the engine doesn't crash, but with a basic_development scenario flag.
        for move in legal_san_moves:
            yield bp.sync(request=bp.BEvent(move, {"scenario": "basic_development"}))

@bp.thread
def prevent_tactical_blunders(board):
    # Dynamically block moves that move a pinned piece and expose a higher value piece
    blocked_moves = []
    semantic_reasons = {}
    my_color = board.turn
    enemy_color = not board.turn
    
    piece_values = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
    
    for move in board.legal_moves:
        from_sq = move.from_square
        moving_piece = board.piece_at(from_sq)
        if not moving_piece: continue
        
        # Simulate move
        board.push(move)
        
        exposed = False
        reason = ""
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.color == my_color and piece_values.get(p.piece_type, 0) > piece_values.get(moving_piece.piece_type, 0):
                attackers = board.attackers(enemy_color, sq)
                if attackers:
                    exposed = True
                    attacker_sq = attackers.pop()
                    attacker_piece = board.piece_at(attacker_sq)
                    reason = f"Moving {chess.piece_name(moving_piece.piece_type)} from {chess.square_name(from_sq)} to {chess.square_name(move.to_square)} would expose our {chess.piece_name(p.piece_type)} on {chess.square_name(sq)} to an attack by the enemy {chess.piece_name(attacker_piece.piece_type)} on {chess.square_name(attacker_sq)}."
                    break
        
        board.pop()
        
        if exposed:
            san_move = board.san(move)
            blocked_moves.append(san_move)
            semantic_reasons[san_move] = reason
            
    if blocked_moves:
        yield bp.sync(block=bp.EventSet(lambda e: e.name in blocked_moves), scenario="prevent_tactical_blunders", semantic_reasons=semantic_reasons)

# ==========================================
# 4. LLM Configuration (OpenRouter + Fallbacks)
# ==========================================
print("\n[+] Connecting to OpenRouter API...")
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"), 
    default_headers={
        "HTTP-Referer": "http://localhost:3000",  
        "X-Title": "Chess Thesis Project - Conflict Phase",
    },
)
MODEL_NAME = "openai/gpt-oss-120b:free" 

def get_llm_explanation(trace_data, max_retries=3):
    """Queries the LLM, but handles 'no-conflict' cases natively to save API calls."""
    
    # [THE FIX] If there was no conflict, we don't need the LLM to explain a debate!
    if trace_data.get('rejected_by') is None or trace_data.get('rejected_by') == 'None':
        return f"The engine selected {trace_data.get('selected_move')} to satisfy the {trace_data.get('requested_by')} rule, as no higher-priority rules blocked it."

    # Otherwise, proceed with the Few-Shot LLM prompt for conflicts
    system_prompt = (
        "You are an expert chess coach. The underlying symbolic chess engine experienced a logic conflict. "
        "You will be provided with the FEN, the engine trace, and a highly specific 'Semantic Reason' generated by the engine. "
        "Your task is to rephrase this Semantic Reason into a natural, educational 2-3 sentence explanation of the chess geometry. "
        "Do NOT invent any board positions or diagonals; rely STRICTLY on the Semantic Reason."
    )
    user_prompt = (
        f"FEN: {trace_data.get('fen')}\n"
        f"The engine wanted to play {trace_data.get('considered_move')} because of the {trace_data.get('requested_by', 'unknown')} rule, "
        f"but the {trace_data.get('rejected_by')} rule blocked it. It instead played {trace_data.get('selected_move')}.\n"
        f"Engine's Semantic Reason for Rejection: {trace_data.get('semantic_reason')}\n"
        f"Coach Explanation:"
    )

    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.1
            )
            return response.choices[0].message.content.strip()
        
        except Exception as e:
            print(f"      [!] API Call Failed (Attempt {attempt + 1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
            else:
                return f"ERROR: LLM failed after {max_retries} attempts."

# ==========================================
# 5. The Batch Runner (Resume + Timer)
# ==========================================
def main():
    script_start_time = time.time()
    csv_filename = "thesis_results_appendix.csv"
    processed_ids = set()

    print(f"--- Starting Batch Evaluation ---")

    # [FEATURE: RESUME CAPABILITY]
    # Check what has already been processed to avoid duplicating work.
    if os.path.exists(csv_filename):
        with open(csv_filename, mode='r', newline='', encoding='utf-8') as file:
            reader = csv.DictReader(file)
            for row in reader:
                processed_ids.add(row["Test ID"])
        print(f"[*] Found existing CSV. Skipping {len(processed_ids)} previously processed tests.")
    
    # Open in 'a' (append) mode. 'w' would overwrite everything!
    with open(csv_filename, mode='a', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        
        # Only write headers if the file was just created
        if not processed_ids:
            writer.writerow(["Test ID", "Category", "Starting FEN", "Considered Move", "Blocked By", "Selected Move", "LLM Explanation"])

        for test in TEST_CASES:
            if test["test_id"] in processed_ids:
                continue # Skip if we already did this one!

            test_start_time = time.time()
            print(f"\nProcessing Test ID {test['test_id']}...")
            
            # 1. Run Engine
            board = chess.Board(test["fen"])
            listener = TraceCaptureListener()
            strategy = ConflictCaptureStrategy()
            b_prog = bp.BProgram(
                bthreads=[
                    capture_enemy_pieces(board), 
                    king_safety_castle(board), 
                    prevent_tactical_blunders(board)
                ],
                event_selection_strategy=strategy,
                listener=listener
            )
            b_prog.run()
            
            # 2. Build Trace
            trace_data = {
                "fen": test["fen"],
                "considered_move": strategy.considered_move,
                "rejected_by": strategy.rejected_by,
                "semantic_reason": strategy.semantic_reason,
                "selected_move": listener.captured_event.name if listener.captured_event else "None",
                "requested_by": listener.captured_event.data.get("scenario", "unknown") if listener.captured_event else "None"
            }
            
            # 3. Query LLM
            print("  -> Querying OpenRouter LLM...")
            explanation = get_llm_explanation(trace_data)
            
            # 4. Write to CSV
            writer.writerow([
                test["test_id"],
                test["category"],
                test["fen"],
                trace_data["considered_move"],
                trace_data["rejected_by"],
                trace_data["selected_move"],
                explanation
            ])
            
            # [FEATURE: HARD DISK FLUSH]
            # Forces the OS to write to disk immediately. If you control-C right after this, data is safe.
            file.flush()
            os.fsync(file.fileno())
            
            test_end_time = time.time()
            print(f"  -> Done in {test_end_time - test_start_time:.2f}s. Output: {explanation[:60]}...")
            time.sleep(1) # Be polite to the free API tier

    # [FEATURE: TOTAL TIMER]
    script_end_time = time.time()
    total_minutes = (script_end_time - script_start_time) / 60
    print(f"\n[+] Batch complete! Total execution time: {total_minutes:.2f} minutes.")
    print(f"[+] Data securely saved to {csv_filename}.")

if __name__ == "__main__":
    main()