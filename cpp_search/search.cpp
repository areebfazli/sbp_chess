#include "search.h"
#include "evaluate.h"

#include <algorithm>
#include <cstring>

TTEntry tt[TT_SIZE];
void clear_tt() { memset(tt, 0, sizeof(tt)); }

static int mvv_lva(thc::ChessRules &board, const thc::Move &m) {
    bool is_cap = board.squares[m.dst] != ' ' || m.special == thc::SPECIAL_WEN_PASSANT || m.special == thc::SPECIAL_BEN_PASSANT;
    if (!is_cap) return 0;
    
    int victim_val = 0;
    char victim = board.squares[m.dst];
    if (m.special == thc::SPECIAL_WEN_PASSANT || m.special == thc::SPECIAL_BEN_PASSANT) {
        victim = 'p';
    }
    switch (tolower(victim)) {
        case 'p': victim_val = 1; break;
        case 'n': victim_val = 3; break;
        case 'b': victim_val = 3; break;
        case 'r': victim_val = 5; break;
        case 'q': victim_val = 9; break;
    }
    
    int attacker_val = 0;
    char attacker = board.squares[m.src];
    switch (tolower(attacker)) {
        case 'p': attacker_val = 1; break;
        case 'n': attacker_val = 3; break;
        case 'b': attacker_val = 3; break;
        case 'r': attacker_val = 5; break;
        case 'q': attacker_val = 9; break;
        case 'k': attacker_val = 100; break;
    }
    
    return victim_val * 100 - attacker_val;
}

float alpha_beta_search(thc::ChessRules &board, int depth, float alpha, float beta, bool is_maximizing, bool my_color, thc::Move &best_move) {
    if (depth <= 0) {
        return quiescence_search(board, alpha, beta, is_maximizing, my_color, 0);
    }
    
    uint64_t hash = board.Hash64Calculate();
    TTEntry &tte = tt[hash % TT_SIZE];
    if (tte.hash == hash && tte.depth >= depth) {
        if (tte.flag == TT_EXACT) {
            best_move = tte.best_move;
            return tte.score;
        }
        if (tte.flag == TT_LOWERBOUND && tte.score >= beta) {
            best_move = tte.best_move;
            return tte.score;
        }
        if (tte.flag == TT_UPPERBOUND && tte.score <= alpha) {
            best_move = tte.best_move;
            return tte.score;
        }
    }

    float alpha_orig = alpha;
    float beta_orig = beta;

    std::vector<thc::Move> moves;
    board.GenLegalMoveList(moves);
    if (moves.empty()) {
        thc::TERMINAL terminal;
        board.Evaluate(terminal);
        if (terminal == thc::TERMINAL_WCHECKMATE || terminal == thc::TERMINAL_BCHECKMATE) {
            return is_maximizing ? -9999.0f : 9999.0f;
        }
        return 0; // Stalemate
    }
    
    // Sort moves (MVV-LVA)
    std::sort(moves.begin(), moves.end(), [&board](const thc::Move &a, const thc::Move &b) {
        return mvv_lva(board, a) > mvv_lva(board, b);
    });

    if (tte.hash == hash) {
        for (size_t i = 0; i < moves.size(); ++i) {
            if (moves[i] == tte.best_move) {
                thc::Move temp = moves[i];
                moves.erase(moves.begin() + i);
                moves.insert(moves.begin(), temp);
                break;
            }
        }
    }

    bool in_check = board.AttackedPiece(board.white ? board.wking_square : board.bking_square);

    if (is_maximizing) {
        float max_eval = -100000.0f;
        int move_index = 0;
        for (auto &m : moves) {
            bool is_cap = board.squares[m.dst] != ' ' || m.special == thc::SPECIAL_WEN_PASSANT || m.special == thc::SPECIAL_BEN_PASSANT;
            board.PushMove(m);
            thc::Move child_best;
            
            float eval = 0.0f;
            if (depth >= 4 && !in_check && !is_cap && move_index >= 8) {
                eval = alpha_beta_search(board, depth - 2, alpha, beta, false, my_color, child_best);
                if (eval > alpha) {
                    eval = alpha_beta_search(board, depth - 1, alpha, beta, false, my_color, child_best);
                }
            } else {
                eval = alpha_beta_search(board, depth - 1, alpha, beta, false, my_color, child_best);
            }
            
            board.PopMove(m);
            
            if (eval > max_eval) {
                max_eval = eval;
                best_move = m;
            }
            if (eval > alpha) alpha = eval;
            if (beta <= alpha) break;
            move_index++;
        }
        
        TTFlag flag;
        if (max_eval <= alpha_orig) flag = TT_UPPERBOUND;
        else if (max_eval >= beta) flag = TT_LOWERBOUND;
        else flag = TT_EXACT;
        
        tte.hash = hash;
        tte.score = max_eval;
        tte.depth = depth;
        tte.flag = flag;
        tte.best_move = best_move;
        
        return max_eval;
    } else {
        float min_eval = 100000.0f;
        int move_index = 0;
        for (auto &m : moves) {
            bool is_cap = board.squares[m.dst] != ' ' || m.special == thc::SPECIAL_WEN_PASSANT || m.special == thc::SPECIAL_BEN_PASSANT;
            board.PushMove(m);
            thc::Move child_best;
            
            float eval = 0.0f;
            if (depth >= 4 && !in_check && !is_cap && move_index >= 8) {
                eval = alpha_beta_search(board, depth - 2, alpha, beta, true, my_color, child_best);
                if (eval < beta) {
                    eval = alpha_beta_search(board, depth - 1, alpha, beta, true, my_color, child_best);
                }
            } else {
                eval = alpha_beta_search(board, depth - 1, alpha, beta, true, my_color, child_best);
            }
            
            board.PopMove(m);
            
            if (eval < min_eval) {
                min_eval = eval;
                best_move = m;
            }
            if (eval < beta) beta = eval;
            if (beta <= alpha) break;
            move_index++;
        }
        
        TTFlag flag;
        if (min_eval >= beta_orig) flag = TT_LOWERBOUND;
        else if (min_eval <= alpha) flag = TT_UPPERBOUND;
        else flag = TT_EXACT;
        
        tte.hash = hash;
        tte.score = min_eval;
        tte.depth = depth;
        tte.flag = flag;
        tte.best_move = best_move;
        
        return min_eval;
    }
}

float quiescence_search(thc::ChessRules &board, float alpha, float beta, bool is_maximizing, bool my_color, int qs_depth) {
    float stand_pat = evaluate_position(board, my_color);
    if (qs_depth >= 8) return stand_pat;
    
    bool in_check = board.AttackedPiece(board.white ? board.wking_square : board.bking_square);
    
    if (!in_check) {
        if (is_maximizing) {
            if (stand_pat >= beta) return stand_pat;
            if (stand_pat > alpha) alpha = stand_pat;
        } else {
            if (stand_pat <= alpha) return stand_pat;
            if (stand_pat < beta) beta = stand_pat;
        }
    }
    
    std::vector<thc::Move> moves;
    board.GenLegalMoveList(moves);
    
    if (moves.empty()) {
        thc::TERMINAL terminal;
        board.Evaluate(terminal);
        if (terminal == thc::TERMINAL_WCHECKMATE || terminal == thc::TERMINAL_BCHECKMATE) {
            return is_maximizing ? -9999.0f : 9999.0f;
        }
        return 0.0f; // Stalemate
    }
    
    std::vector<thc::Move> captures;
    if (in_check) {
        captures = std::move(moves);
    } else {
        for (auto &m : moves) {
            bool is_cap = (board.squares[m.dst] != ' ' || m.special >= thc::SPECIAL_PROMOTION_QUEEN);
            bool gives_check = false;
            if (!is_cap && qs_depth < 4) { // Limit check extensions to prevent explosion
                board.PushMove(m);
                gives_check = board.AttackedPiece(board.white ? board.wking_square : board.bking_square);
                board.PopMove(m);
            }
            if (is_cap || gives_check) {
                captures.push_back(m);
            }
        }
    }
    
    if (captures.empty()) return stand_pat;
    
    std::sort(captures.begin(), captures.end(), [&board](const thc::Move &a, const thc::Move &b) {
        return mvv_lva(board, a) > mvv_lva(board, b);
    });
    
    if (is_maximizing) {
        float max_eval = in_check ? -100000.0f : stand_pat;
        for (auto &m : captures) {
            board.PushMove(m);
            float result = quiescence_search(board, alpha, beta, false, my_color, qs_depth + 1);
            board.PopMove(m);
            if (result > max_eval) {
                max_eval = result;
            }
            if (result > alpha) alpha = result;
            if (beta <= alpha) break;
        }
        return max_eval;
    } else {
        float min_eval = in_check ? 100000.0f : stand_pat;
        for (auto &m : captures) {
            board.PushMove(m);
            float result = quiescence_search(board, alpha, beta, true, my_color, qs_depth + 1);
            board.PopMove(m);
            if (result < min_eval) {
                min_eval = result;
            }
            if (result < beta) beta = result;
            if (beta <= alpha) break;
        }
        return min_eval;
    }
}

std::pair<float, std::string> search(thc::ChessRules& cr, int depth) {
    bool my_color = !cr.white;
    thc::Move best_move;
    best_move.Invalid();
    
    float score = alpha_beta_search(cr, depth, -100000.0f, 100000.0f, false, my_color, best_move);
    std::string best_move_str = best_move.Valid() ? best_move.TerseOut() : "";
    
    return {score, best_move_str};
}

std::pair<float, std::string> search_semantic(thc::ChessRules& board, int depth, const std::vector<std::pair<std::string, float>>& candidates) {
    bool my_color = board.white;
    float best_semantic_score = -1000000.0f;
    std::string best_uci = "";
    
    for (const auto& candidate : candidates) {
        std::string uci = candidate.first;
        float priority = candidate.second;
        
        thc::Move m;
        m.TerseIn(&board, uci.c_str());
        
        board.PushMove(m);
        thc::Move child_best;
        float raw_alpha = ((best_semantic_score - priority) / 10.0f) - 0.001f;
        float raw_eval = alpha_beta_search(board, depth - 1, raw_alpha, 100000.0f, false, my_color, child_best);
        board.PopMove(m);
        
        float total_score = (raw_eval * 10.0f) + priority;
        if (total_score > best_semantic_score) {
            best_semantic_score = total_score;
            best_uci = uci;
        }
    }
    return {best_semantic_score, best_uci};
}

