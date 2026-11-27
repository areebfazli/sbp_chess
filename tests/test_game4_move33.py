from sbp_engine.core import DualBoard
from sbp_engine.api import get_engine_move
from sbp_engine.core import EngineMemory

def test_game4_move33():
    moves = "Nf3 c6 Nc3 g6 e4 Bg7 d4 h6 Bd3 d6 Bd2 e5 dxe5 Bg4 exd6 Qxd6 O-O Nd7 a3 O-O-O Be2 Bxf3 Bxf3 Qc7 Be1 Ne5 Qe2 h5 Rd1 Ne7 Rxd8+ Qxd8 a4 Qc7 Bd2 Re8 Rd1 Bf6 Bh6 Kb8 Rd2 Qa5 Rd6 Ng8 Be3 Qb4 Rd1 Qxb2 Nb1 Qb4 Nd2 Rd8 Rb1 Qd6 a5 Rd7 a6 b6 Nc4 Nxc4 Qxc4 Kc8 Rb4 Be5"
    
    board = DualBoard()
    for move in moves.split():
        board.push_san(move)
        
    memory = EngineMemory()
    
    move_san, reason = get_engine_move(board, memory)
    
    assert move_san != "Qxc6+", f"Engine blundered with {move_san}"
    assert move_san in ["h3", "g3", "h4", "g4", "f3", "f4", "Kh1"], f"Engine played {move_san}, expected a safe move like h3 or g3"
